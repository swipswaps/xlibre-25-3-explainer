XLIBRE 25.3 ARCHITECTURAL EXPLAINER
===================================

HOW WE GOT HERE
Built on the dual-plane pattern from swipswaps/receipts-ocr,
receipts-ocr-rag, receipts-ocr-rag-v2, proxmox-orchestrator, and
pulumi-homelab-explainer. Initial scaffolding hit npm lockfile, git
identity, gh auth, Pages site creation, and port-8080 collision issues
before Pages (workflow mode) went live at:
https://swipswaps.github.io/xlibre-25-3-explainer/

WHERE WE ARE
- GitHub Pages workflow deploy: active (build_type=workflow)
- Local Docker backend: http://127.0.0.1:8000/api/health (SQLite WAL + FTS5 + sqlite-vec)
- XLibre 25.3.0 (2026-12-21): beta pre-release; treat explicit sync,
  Xsixel, draft Xnamespace, and KDrive Xmodesetting as experimental.

HOW TO USE
1. Browse the explainer, D3 maturity chart, and Three.js buffer view
   on GitHub Pages or locally.
2. Start or verify the local backend:
   docker compose up -d --build
   curl -fsS http://127.0.0.1:8000/api/health
3. Record validation checkpoints (persists to SQLite WAL when online,
   localStorage when offline) and search via FTS5.
4. Check port 8080 before binding Nginx:
   ss -tulpn 'sport = :8080'

PRIMARY REFERENCES
- https://linuxiac.com/xlibre-25-3-released-with-explicit-sync-x11-desktops-inside-terminals/
- https://github.com/X11Libre/xserver
