XLIBRE 25.3 ARCHITECTURAL EXPLAINER
===================================

HOW WE GOT HERE
---------------
This repository follows the dual-plane pattern from swipswaps/receipts-ocr,
receipts-ocr-rag, receipts-ocr-rag-v2, proxmox-orchestrator, and
pulumi-homelab-explainer: static React/Vite on GitHub Pages plus optional
local Docker FastAPI + SQLite WAL/FTS5.

WHERE WE ARE
------------
GitHub Pages:
https://swipswaps.github.io/xlibre-25-3-explainer/

Local Docker backend:
http://127.0.0.1:8000/api/health

Local Docker frontend:
http://127.0.0.1:8081/

HOW TO USE
----------
1. Open the GitHub Pages URL or the local Docker frontend URL.
2. Use the Explicit Sync, Xsixel, Xnamespace, and Xmodesetting labs.
3. Record validation checkpoints. They persist to SQLite WAL when online
   and to browser localStorage when the backend is unreachable.
4. Start the stack:
   docker compose up -d --build
   curl -fsS http://127.0.0.1:8000/api/health

PRIMARY REFERENCES
------------------
https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
https://github.com/X11Libre/xserver/pull/4256
https://github.com/X11Libre/xserver/blob/9c333562c0a779cb03a9cfa23b84e0ce87c15b61/doc/Xnamespace-protocol.md
https://linuxiac.com/xlibre-25-3-released-with-explicit-sync-x11-desktops-inside-terminals/
