XLIBRE 25.3 ARCHITECTURAL EXPLAINER
===================================

GUIDED TOUR
-----------
The app opens on a guided walkthrough with eight ordered steps:
1. Explicit Sync lab
2. Xsixel lab
3. Xnamespace lab
4. Xmodesetting lab
5. Start or verify local backend
6. Record a validation checkpoint
7. Search checkpoints (SQLite FTS5 or LIKE fallback)
8. Done: summary and links

Progress is saved in browser localStorage under xlibre_25_3_tour_v1.
Use Back, Mark complete and continue, or click any stepper entry.
Use Reset tour to start over.

HOW WE GOT HERE
---------------
This repository follows the dual-plane pattern from swipswaps/receipts-ocr,
receipts-ocr-rag, receipts-ocr-rag-v2, proxmox-orchestrator, and
pulumi-homelab-explainer: static React/Vite on GitHub Pages plus optional
local Docker FastAPI + SQLite WAL/FTS5.

WHERE WE ARE
------------
GitHub Pages static site:
https://swipswaps.github.io/xlibre-25-3-explainer/

Local Docker backend health:
http://127.0.0.1:8000/api/health

Local Docker frontend:
http://127.0.0.1:8081/

HOW TO USE
----------
1. Open the GitHub Pages URL or the local Docker frontend URL.
2. Follow the guided tour steps in order. Each lab step explains its goal
   and provides the controls to complete it.
3. In step 5, run:
   docker compose up -d --build
   curl -fsS http://127.0.0.1:8000/api/health
   Then press Probe now in the app.
4. In step 6, save a validation checkpoint. It persists to SQLite WAL when
   the backend is online and to browser localStorage when offline.
5. In step 7, search checkpoints. SQLite FTS5 is used when online; the
   backend falls back to LIKE for punctuation-heavy queries.

TROUBLESHOOTING
---------------
Problem: Pages site returns 404 after deploy.
Fix:
1. Confirm remote default branch is main:
   gh repo edit swipswaps/xlibre-25-3-explainer --default-branch main
2. Confirm Pages build_type is workflow:
   gh api repos/swipswaps/xlibre-25-3-explainer/pages
3. If Pages is missing, create it:
   gh api --method POST repos/swipswaps/xlibre-25-3-explainer/pages -f build_type=workflow
4. If Pages is legacy, switch it:
   gh api --method PUT repos/swipswaps/xlibre-25-3-explainer/pages -f build_type=workflow
5. Confirm pages.yml uses configure-pages@v5 with enablement: true,
   upload-pages-artifact@v4, and deploy-pages@v4. Do not mix
   upload-pages-artifact@v3 with deploy-pages@v4.
6. Re-run the workflow:
   gh workflow run pages.yml -R swipswaps/xlibre-25-3-explainer
7. If configure-pages still 404s with only GITHUB_TOKEN, enable Pages
   once in Settings, Pages, Source: GitHub Actions, then re-run.
8. Poll the run:
   gh run list -R swipswaps/xlibre-25-3-explainer --limit 1
9. Probe the live URL:
   curl -I -sS https://swipswaps.github.io/xlibre-25-3-explainer/

Problem: GitHub Pages returns 404.
Fix:
gh api repos/swipswaps/xlibre-25-3-explainer/pages
gh api --method POST repos/swipswaps/xlibre-25-3-explainer/pages -f build_type=workflow
gh api --method PUT repos/swipswaps/xlibre-25-3-explainer/pages -f build_type=workflow
gh workflow run pages.yml -R swipswaps/xlibre-25-3-explainer

Problem: deploy-pages reports "Ensure GitHub Pages has been enabled".
Fix:
pages.yml uses actions/configure-pages@v5 with enablement: true. If the
token lacks Pages administration permission, enable Pages once in
repository Settings, Pages, Source: GitHub Actions, then re-run pages.yml.

Problem: deploy job cannot find the github-pages artifact.
Fix:
Use actions/upload-pages-artifact@v4 with actions/deploy-pages@v4. Do not
mix upload-pages-artifact@v3 with deploy-pages@v4.

Problem: npm run build fails with "vite: command not found".
Fix:
Run npm ci when package-lock.json exists, else npm install. Verify
node_modules/.bin/vite exists before building.

Problem: frontend container cannot bind 127.0.0.1:8080.
Fix:
ss -tulpn 'sport = :8080'
FRONTEND_PORT=18080 docker compose up -d --build
Backend CORS allows any 127.0.0.1 or localhost port via allow_origin_regex.

Problem: UI says offline-localStorage even though /api/health is 200.
Fix:
Check browser CORS and mixed-content blocking. From HTTPS GitHub Pages,
browsers may block HTTP loopback fetching. Run the frontend locally or
permit insecure localhost in the browser for testing.

Problem: gh api Pages calls return 403 or 404.
Fix:
Authenticate with a token that can administer the repository and manage
GitHub Pages settings.

Problem: gh workflow run says workflow not found.
Fix:
Push main first, then run gh workflow run pages.yml -R swipswaps/xlibre-25-3-explainer.

Problem: sqlite-vec reports fallback.
Fix:
Expected when the native extension cannot load. Backend keeps running with
SQLite WAL and FTS5. Check /api/health for vec_available.

Problem: FTS search returns HTTP 500 for punctuation-heavy queries.
Fix:
Backend quotes alphanumeric tokens for FTS5 and falls back to LIKE on
sqlite3.OperationalError. Restart the backend after updating main.py.


EXECUTE BUTTONS (COMPLETE THE OPERATION)
----------------------------------------
Each lab has an Execute button that runs the operation and records
a result as a checkpoint. This is not just a description:
- Explicit Sync: Execute Explicit Sync runs acquire -> scanout ->
  release and records the full stage sequence and verdict.
- Xsixel: Execute Xsixel frame encodes the current damage patch and
  records raw/encoded KB and input-stall risk.
- Xnamespace: Execute access attempt performs the access check for
  the selected source/target, produces a decision (allowed/blocked),
  and records it as a checkpoint.
- Xmodesetting: Execute readiness check runs the DRM/KMS readiness
  check for the selected profile and records the verdict.

Each completed operation is saved to SQLite WAL when the local Docker
backend is online, or to browser localStorage when offline. The result
panel under each lab shows the executed parameters, the decision, the
timestamp, and where the result was recorded.


SELF-CHECK PANEL
----------------
The app has a Self-check panel at the top with a Run self-check
button. It verifies the app and its dual-plane environment from
inside the browser, including latency and connectivity:
- DOM: guided-tour heading and stepper buttons rendered.
- State: clients[] has a superpower field, labRuns state exists,
  executeLab handler is present.
- Backend latency: /api/health is sampled 5 times. The panel reports
  min, median, max, and jitter (max minus min) in milliseconds.
  Median above 500ms is marked SLOW.
- Backend TTFB: /api/health total round-trip is reported.
- Backend GET /api/checkpoints latency in milliseconds.
- Backend POST then GET /api/checkpoints round-trip latency.
- Every backend fetch uses AbortSignal.timeout(3000). A hung backend
  is reported as TIMEOUT after 3 seconds instead of freezing the panel.
- GitHub Pages reachability uses a 3-stage path: normal CORS fetch,
  then no-cors retry, then genuine unreachable. From HTTPS GitHub Pages,
  fetching http://127.0.0.1:8000 is blocked as mixed content before CORS
  runs; that is reported as blocked, not as a backend failure. Run the
  frontend locally or from the Docker Nginx UI for a readable response.
Each result shows OK, FAIL, or TIMEOUT with detail. Failures are
reported, not thrown, so the app keeps working.
The app has a Self-check panel at the top with a Run self-check
button. It verifies the app and its dual-plane environment from
inside the browser:
- DOM: guided-tour heading and stepper buttons rendered.
- State: clients[] has a superpower field, labRuns state exists,
  executeLab handler is present.
- Backend: GET /api/health returns status=ok, GET /api/checkpoints
  returns an array, POST then GET /api/checkpoints round-trips a
  marker checkpoint.
- Pages: fetch of the GitHub Pages URL reports its status. From
  localhost this may be reported as blocked by CORS or mixed
  content; that is expected and is not a failure of the app.
Each result shows OK or FAIL with detail. Failures are reported,
not thrown, so the app keeps working.

PRIMARY REFERENCES
------------------
https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
https://github.com/X11Libre/xserver/pull/4256
https://github.com/X11Libre/xserver/blob/9c333562c0a779cb03a9cfa23b84e0ce87c15b61/doc/Xnamespace-protocol.md
https://github.com/X11Libre/xserver/pull/3695
https://linuxiac.com/xlibre-25-3-released-with-explicit-sync-x11-desktops-inside-terminals/
https://mallory.ai/stories/01a29cff-923a-7e26-b0cb-cd419cde92a7
https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages
https://docs.github.com/en/rest/pages/pages
https://fastapi.tiangolo.com/tutorial/cors/

HOST X SERVER INTEGRATION
-------------------------
The backend exposes GET /api/xlibre/status. When the backend container runs
with pid: host (set in docker-compose.yml) and /tmp/.X11-unix is mounted,
the endpoint reports whether a host X server is running and whether it is
XLibre or Xorg. The frontend header shows "Host X: <vendor> (detected|not detected)".
Note: pid: host grants the container visibility of host processes. This is
acceptable for a local explainer but should be restricted in shared environments.

DEPENDENCY MANAGEMENT
---------------------
Two scripts manage dependencies so installs are idempotent and verifiable:

  scripts/explainer_deps.sh [check|install|verify]
    check   : reports node_modules, playwright, docker compose config, python3
    install : npm ci (or npm install), @playwright/test, chromium cache
    verify  : py_compile backend/main.py, npm run build, docker compose config

  scripts/xlibre_deps.sh [check|install|verify|uninstall]
    check     : reports stock Xorg vs XLibre packages, binaries, copr repo
    install   : backs up /etc/X11/xorg.conf*, writes ~/xlibre-rollback.sh,
                enables @xlibre/xlibre-xserver copr, installs
                xlibre-xserver + xlibre-xf86-input-libinput --allowerasing
    verify    : prints installed package versions and Xlibre/Xorg -version
    uninstall : reinstalls stock Xorg, removes XLibre, idempotent

Typical sequence:
  bash scripts/explainer_deps.sh install
  bash scripts/xlibre_deps.sh check
  bash scripts/xlibre_deps.sh install      # host XLibre swap, no reboot
  reboot
  curl -sS http://127.0.0.1:8000/api/xlibre/status | python3 -m json.tool

Notes:
- xlibre_deps.sh is Fedora/RHEL family only. For other distros, use the
  source build or the container route documented earlier.
- No script reboots. Reboot manually after xlibre_deps.sh install.
- Rollback: bash ~/xlibre-rollback.sh
