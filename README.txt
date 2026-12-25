XLIBRE 25.3 ARCHITECTURAL EXPLAINER
===================================

HOW WE GOT HERE
---------------
This repository follows the dual-plane pattern established in
swipswaps/receipts-ocr, receipts-ocr-rag, receipts-ocr-rag-v2,
proxmox-orchestrator, and pulumi-homelab-explainer. A static React/Vite
frontend is deployed on GitHub Pages. An optional local Docker FastAPI
backend provides SQLite WAL, FTS5 search, and guarded sqlite-vec loading.

Earlier iterations exposed four recurring failures:
1. npm install --package-lock-only did not populate node_modules, so
   npm run build failed with "vite: command not found".
2. Host port 8080 was already occupied, so the frontend container could
   not bind 127.0.0.1:8080.
3. GitHub Pages needed build_type=workflow. A legacy Pages configuration
   does not consume the actions/deploy-pages workflow artifact.
4. The Pages workflow used upload-pages-artifact@v3 with
   deploy-pages@v4. The v3 artifact backend is not compatible with v4,
   so the deploy job could not find the artifact.

WHERE WE ARE
------------
GitHub Pages static site:
https://swipswaps.github.io/xlibre-25-3-explainer/

Local Docker backend health:
http://127.0.0.1:8000/api/health

Local Docker frontend:
http://127.0.0.1:8081/

XLibre 25.3.0 is a beta pre-release published 2026-12-21. The release
notes list explicit sync through DRI3 1.4 and Present 1.4, Xsixel,
draft Xnamespace management, Xmodesetting, CTA-861-G HDR metadata
parsing groundwork, and multiple security fixes.

HOW TO USE
----------
1. Open the GitHub Pages URL or the local Docker frontend URL.
2. Use the four labs:
   Explicit Sync: step through acquire point, scanout, and release
   point. Compare implicit synchronization against PresentPixmapSynced.
   Xsixel: adjust damage percentage, SIXEL+ negotiation, nonblocking
   terminal writes, and SSH latency. Inspect encoded bandwidth and
   input-stall risk.
   Xnamespace: assign clients to root or logical namespaces. Probe
   cross-namespace access. Inspect why the draft protocol is not an
   OS sandbox.
   Xmodesetting: compare AMD amdgpu, Intel Ivy Bridge HD 4000, and
   generic DRM/KMS profiles. Toggle GLAMOR and rotation. Inspect
   readiness and caveats.
3. Start or verify the local backend:
   docker compose up -d --build
   curl -fsS http://127.0.0.1:8000/api/health
4. Record validation checkpoints. They persist to SQLite WAL when the
   backend is online and to browser localStorage when offline.
5. Search checkpoints through SQLite FTS5 when online. The backend
   falls back to LIKE for punctuation-heavy queries.

TROUBLESHOOTING
---------------
Problem: GitHub Pages returns 404.
Fix:
1. Confirm the repository default branch is main.
2. Confirm Pages build_type is workflow:
   gh api repos/swipswaps/xlibre-25-3-explainer/pages
3. If Pages is missing, create it:
   gh api --method POST repos/swipswaps/xlibre-25-3-explainer/pages -f build_type=workflow
4. If Pages is legacy, switch it:
   gh api --method PUT repos/swipswaps/xlibre-25-3-explainer/pages -f build_type=workflow
5. Re-run the workflow:
   gh workflow run pages.yml -R swipswaps/xlibre-25-3-explainer

Problem: deploy-pages reports "Ensure GitHub Pages has been enabled".
Fix:
The workflow now uses actions/configure-pages@v5 with enablement: true.
If the token lacks Pages administration permission, enable Pages once in
repository Settings, Pages, Source: GitHub Actions, then re-run pages.yml.

Problem: deploy job cannot find the github-pages artifact.
Fix:
Use actions/upload-pages-artifact@v4 with actions/deploy-pages@v4.
Do not mix upload-pages-artifact@v3 with deploy-pages@v4.

Problem: npm run build fails with "vite: command not found".
Fix:
Run npm ci when package-lock.json exists. If it does not exist, run
npm install. Verify node_modules/.bin/vite exists before building.
Do not rely on npm install --package-lock-only to populate node_modules.

Problem: frontend container cannot bind 127.0.0.1:8080.
Fix:
Check the listener:
ss -tulpn 'sport = :8080'
Stop the stale process or set FRONTEND_PORT to a free loopback port:
FRONTEND_PORT=18080 docker compose up -d --build
The backend CORS now allows any 127.0.0.1 or localhost port via
allow_origin_regex, so a dynamically chosen port still works.

Problem: UI says offline-localStorage even though /api/health is 200.
Fix:
Check browser CORS. The frontend origin must be allowed. The backend
allows https://swipswaps.github.io and any http or https loopback origin.
If you changed ports, reload after the backend restart.
From an HTTPS GitHub Pages site, browsers may still block HTTP loopback
fetching as mixed content. Run the frontend locally or permit insecure
localhost in the browser for testing.

Problem: gh api Pages calls return 403 or 404.
Fix:
Authenticate with a token that can administer the repository and manage
GitHub Pages settings. Then re-run the Pages API POST or PUT command.

Problem: gh workflow run says workflow not found.
Fix:
The workflow file must exist on the remote default branch. Push main
first, then run:
gh workflow run pages.yml -R swipswaps/xlibre-25-3-explainer

Problem: sqlite-vec reports fallback.
Fix:
This is expected when the native extension cannot load. The backend
keeps running with SQLite WAL and FTS5. Check /api/health for
vec_available. Do not treat vec_available=false as a startup failure.

Problem: FTS search returns HTTP 500 for punctuation-heavy queries.
Fix:
The backend quotes alphanumeric tokens for FTS5 and falls back to LIKE
on sqlite3.OperationalError. Restart the backend after updating main.py.

FIXES APPLIED BY THIS SCRIPT
----------------------------
1. pages.yml uses actions/configure-pages@v5 with enablement: true.
2. pages.yml uses actions/upload-pages-artifact@v4 with deploy-pages@v4.
3. pages.yml does not use actions/setup-node cache: npm, so a missing
   lockfile cannot fail before the install fallback.
4. backend/main.py uses allow_origin_regex for any loopback port.
5. README.txt now expands the actual FRONTEND_PORT value.
6. Git push success is checked before Pages provisioning.
7. The remote default branch is set to main before workflow dispatch.
8. Pages build_type is verified after POST or PUT before running pages.yml.

VERIFICATION COMMANDS
---------------------
python3 -m py_compile backend/main.py
npm ci
npm run build
docker compose config
curl -fsS http://127.0.0.1:8000/api/health
curl -I -sS http://127.0.0.1:8081/
curl -I -sS https://swipswaps.github.io/xlibre-25-3-explainer/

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
