XLIBRE 25.3 GUIDED EXPLAINER

Try XLibre 25.3's four new graphics features in a browser before you try
them on your desktop. XLibre 25.3.0 is a beta.

Live site:  https://swipswaps.github.io/xlibre-25-3-explainer/


QUICK START

  python3 scripts/host_probe.py
  docker compose up -d --build
  xdg-open http://127.0.0.1:8080/

Port 8080 taken?  FRONTEND_PORT=8081 docker compose up -d --build
The ship script reuses whichever port your frontend already has.


THE SIX STEPS

Each step lists tasks. They tick themselves off when you do them. Press
Show me to see which control to use.

1. Explicit Sync
   Remove the fence and watch an unfinished frame reach the screen. Then
   switch to PresentPixmapSynced at the same GPU load.
2. Xsixel
   Encodes real SIXEL bytes. Download the file and view it in a SIXEL
   terminal:   xterm -ti vt340     then     cat xsixel-window.six
   It also gives commands to run the real Xsixel (see REAL 25.3 SERVERS).
3. Xnamespace
   Shows what one client may do to another, and generates a test you can
   run on a real 25.3.0 server.
4. Xmodesetting
   Builds a launch command from what your card supports. Run it from a text
   console, never inside your desktop.
5. Backend
   Connects SQLite storage and your host probe.
6. Record and search
   Notes go to SQLite. Without a backend they stay in the browser and are
   sent when it next connects. You can delete notes, one at a time or all
   those left by this project's own tests.


REAL 25.3 SERVERS, WITHOUT CHANGING YOUR DESKTOP

  docker build -t xlibre-lab lab

This builds Xvfb and Xsixel from the 25.3.0 tag, in a container. The first
build takes a few minutes. Then:

  Xnamespace  press Copy test in step 3 and paste it in a terminal
  Xsixel      docker run --rm -it --network none xlibre-lab xsixel-demo

Xmodesetting is not included. It takes over the real display, so it needs
XLibre 25.3 installed on the computer itself.


WHAT IS REAL AND WHAT IS A MODEL

Real:   the SIXEL and RGB24 bytes, the ns.conf file, the host probe, SQLite.
Model:  sync timing, link speed, the Xmodesetting plan.
Tested: the Xnamespace answers match Xvfb built from the 25.3.0 tag. The
        frame pacing matches traces recorded from upstream pacing.c.

Facts that surprise people
  root is not fully unrestricted. Events from other namespaces are dropped
  and its clipboard is separate.
  Xmodesetting 25.3.0 cannot offer explicit sync. Use Xorg with the
  modesetting or amdgpu driver for that.


TROUBLESHOOTING

Site says "not connected" on GitHub Pages
  Firefox and Chrome ask before a site may reach your computer. Press
  Connect, then Allow. If you chose Block, change it first:
    Firefox  Settings, Privacy & Security, Permissions,
             Device apps and services
    Chrome   the icon left of the address, Site settings
  Or use your local copy, which never needs to ask. Its address:
    docker compose port frontend 80

Site says "not connected" on your local copy
  It retries by itself. Check:  docker compose ps

Xmodesetting step says "No card detected"
  Run  python3 scripts/host_probe.py  on the host, then press Connect now.
  "Permission denied" means your user cannot open /dev/dri.

Xsixel demo exits at once
  Your terminal does not support SIXEL. Try  xterm -ti vt340

"port is already allocated"
  See which program has it:   ss -ltnp 'sport = :8080'

"vite: command not found"
  Run  npm ci  first.

Pages returns 404
  gh api repos/OWNER/REPO/pages --jq .build_type       must say: workflow
  gh run list -R OWNER/REPO --limit 3                  must say: success

Undo the last upgrade
  Restore the files from .backups/ (newest folder), or run  git revert HEAD


CHECKS

  node scripts/test_xnamespace_logic.mjs     lab engines
  npm run build                              production bundle
  LOCAL_URL=http://127.0.0.1:8080/ npx playwright test


OTHER SCRIPTS

  scripts/explainer_deps.sh   check, install or verify this project's tools
  scripts/ship.sh             apply a patch, test it, publish it
  scripts/xlibre_deps.sh      install or remove XLibre on Fedora. This
                              replaces your X server. Read it first.
                              To undo from a text console (Ctrl+Alt+F3):
                              ~/xlibre-rollback.sh


PRIVACY

data/host_probe.json describes your hardware. It is ignored by git and is
served only on 127.0.0.1.


SOURCES

  https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
  https://github.com/X11Libre/xserver/tree/xlibre-xserver-25.3.0
  https://developer.chrome.com/blog/local-network-access
  https://support.mozilla.org/en-US/kb/control-personal-device-local-network-permissions-firefox
  https://www.sqlite.org/fts5.html
