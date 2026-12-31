XLIBRE 25.3 GUIDED EXPLAINER: MANUAL

README.md says how to install, update and remove it, where the project is,
how it got there and what comes next.
This file is the full manual, for reading in a terminal.

Try XLibre 25.3's four new graphics features in a browser before you try
them on your desktop. XLibre 25.3.0 is a beta.

Live site:  https://swipswaps.github.io/xlibre-25-3-explainer/


QUICK START

  bash install.sh               install it, and later update it
  bash install.sh --check       only say what is missing
  bash install.sh --uninstall   remove it; your notes stay
Its first lines explain the other options. The log is in ~/.cache/xlab.

By hand:
  python3 scripts/host_probe.py
  python3 scripts/page_port.py  a free port, 8080 if possible
  docker compose up -d --build --wait
The storage gets port 8000, or the next free one.
The page keeps the port that it has.


THE CONTROL DESK

  scripts/xlab.sh control         open the page with working buttons
  scripts/xlab.sh control stop    end the helper; your programs stay open
  scripts/xlab.sh control renew   after an update: start the helper again, if it is
                                  still the old one; open pages go on
  scripts/xlab.sh control menu    put it in your desktop's menu. To take it out:
                                  scripts/xlab.sh menu --remove control desk
  scripts/xlab.sh control site    show your own page inside the public site
  scripts/xlab.sh control url     an address that works once, if no page opened

At the top of the page:
  The box    type part of a name and press Enter: a program, setting, tool,
             open window, file or command. Key / goes there.
  Pins       the star puts anything at the top. Keys 1 to 9 start it.
  Programs   press one to start it on a 25.3.0 screen, inside a terminal, or
             on your normal desktop.
  Tools      test, compare, add to your menu, check after GParted.
  Settings   your desktop's own settings. They always open on your desktop.
  Screens    each 25.3.0 window is a screen. Bring it to the front or back,
             and do the same with each window on it, or hide, zoom, close it.
             Hidden windows wait at the bottom of their screen.
Without the helper, and on the public site, the buttons copy the command.
README.md says who may press them.


YOUR OTHER COMPUTERS

  scripts/xlab.sh control nodes NAME=ADDRESS ...   add them and open the desk
  scripts/xlab.sh node list                        can each be reached?
  scripts/xlab.sh node signin NAME                 set up ssh keys, once
  scripts/xlab.sh node run NAME PROGRAM            on that node's own desktop
  scripts/xlab.sh node open FROM TO PROGRAM        runs on FROM, its window opens
                                                   on TO. "here" is this computer
  scripts/xlab.sh node show NAME SCREEN PROGRAM    runs there, shows in a 25.3.0
                                                   screen here
  scripts/xlab.sh node text NAME COMMAND           prints what it says
  scripts/xlab.sh node copy FROM:PATH TO:FOLDER    copies a file or folder
  scripts/xlab.sh node tasks [NAME]                its busiest programs
  scripts/xlab.sh node messages [NAME] [COUNT]     its errors and warnings
  scripts/xlab.sh node task NAME end PID           or force, pause, continue,
                                                   slower, normal, restart,
                                                   limit25, limit50, limit100,
                                                   unlimit
  scripts/xlab.sh node check                       can a window go from each
                                                   node to each other one?
  scripts/xlab.sh node audit [NAME]                why the live picture is slow:
                                                   both computers and every way
                                                   between them
  scripts/xlab.sh node picture [NAME]              how smooth it was the last times,
                                                   and what was different on days
                                                   when it was better
  scripts/xlab.sh node try [NAME]                  sends a made-up video from
                                                   there: how smooth is it?
  scripts/xlab.sh node speed [NAME]                only how fast it could be
  scripts/xlab.sh node why [NAME]                  what holds a computer up: which
                                                   program, what it waits for
  scripts/xlab.sh node prove [NAME [PID]]          pauses it for 4 s and measures
                                                   whether the waiting stops
  scripts/xlab.sh node wake NAME                   switches its monitor on
  scripts/xlab.sh node package NAME reinstall X    or upgrade; asks before
  scripts/xlab.sh node terminal NAME               a shell there; with tmux it
                                                   survives a dropped connection
  scripts/xlab.sh node setup NAME                  put this project there too
  scripts/xlab.sh node help                        everything else

An address can be USER@ADDRESS:PORT,via=NAME. "via" goes through another node.
On the node: sudo dnf install openssh-server
             sudo systemctl enable --now sshd
"Its server key has changed": if you installed that computer again yourself,
run  ssh-keygen -R ADDRESS  and set up sign-in again. If not, find out why.


THE SEVEN STEPS

Each step lists tasks. They tick themselves off when you do them. Press
Show me to see which control to use.

1. Use it
   Choose what you want to do and one of your own programs. The page gives
   you the command, says what you should see, and shows what is running and
   what happened. Press "It works" or "It has a problem" to keep a list of
   the programs you have tried.
2. Explicit Sync
   Remove the fence and watch an unfinished frame reach the screen. Then
   switch to PresentPixmapSynced at the same GPU load.
3. Xsixel
   Encodes real SIXEL bytes. Download the file and view it in a SIXEL
   terminal:   xterm -ti vt340     then     cat xsixel-window.six
   It also gives commands to run the real Xsixel (see USE XLIBRE 25.3).
4. Xnamespace
   Shows what one client may do to another, and generates a test you can
   run on a real 25.3.0 server.
5. Xmodesetting
   Builds a launch command from what your card supports. Run it from a text
   console, never inside your desktop.
6. Backend
   Connects SQLite storage and your host probe.
7. Record and search
   Notes go to SQLite. Without a backend they stay in the browser and are
   sent when it next connects. You can delete notes, one at a time or all
   those left by this project's own tests.


USE XLIBRE 25.3 WITH YOUR OWN PROGRAMS

Your desktop keeps its own X server. The first command builds the 25.3.0
servers in a container, once. That takes 2 to 20 minutes.

  scripts/xlab.sh apps                  programs you have
  scripts/xlab.sh run work PROGRAM      a separate window named work
  scripts/xlab.sh run work              the same; it picks a program
  scripts/xlab.sh open FILE             a file, in the program you use for it
  scripts/xlab.sh test                  try the next 6 programs not yet tested
  scripts/xlab.sh test firefox "kate a.txt"     or the ones you name; "next" adds the next 6,
                                                "all" every untested one, "again" the failed ones
  scripts/xlab.sh sixel PROGRAM         inside a terminal
  ssh -t YOU@COMPUTER 'FOLDER/scripts/xlab.sh sixel PROGRAM'
  scripts/xlab.sh list
  scripts/xlab.sh log                   what happened, with times (UTC)
  scripts/xlab.sh stop                  close them all

  scripts/xlab.sh test editors          type a sentence in each text editor
                                        and LibreOffice Writer,
                                        save, and check the saved file
  scripts/xlab.sh compare               is 25.3.0 to blame for the failures?
                                        opens them on your own desktop too

A test opens each program, checks that it draws something and answers F10 or
Shift+Tab, takes a small picture and closes it. It never types in a program that
runs as administrator. The results are on the page. VS Code and browsers are
tested with an empty profile, and text editors with empty settings and a file
made for the test, never one of yours. A test cannot tell whether a program works well:
look at the picture, then press "It works" or "It has a problem".

To use a program on 25.3 every day, put it in your menu:
  scripts/xlab.sh menu PROGRAM            adds "PROGRAM (XLibre 25.3.0)"
  scripts/xlab.sh menu --remove PROGRAM

To carry copied text across (needs xclip: sudo dnf install xclip):
  scripts/xlab.sh copy-in                 from your desktop into the window
  scripts/xlab.sh copy-out                from the window to your desktop
Add the window's name if several are open.

Each name is its own X server, with its own clipboard and keyboard. Use one
name per project, or to try a program on 25.3 before you upgrade.
Bigger window:   XLAB_SIZE=1600x900 scripts/xlab.sh run work PROGRAM

It is not a sandbox for malware. Programs still run as you, with your files
and network.

Why not Xnamespace? On a real 25.3.0 server GTK 3 programs stop with
BadAccess, and a window manager cannot see windows in other namespaces.
xterm works. To see it yourself, press Copy test in step 4.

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
  uBlock Origin can block it too: its filter list "Block Outsider Intrusion
  into LAN". Turn uBlock off for this site.
  Or use your local copy, which never needs to ask. Its address:
    docker compose port frontend 80

Site says "not connected" on your local copy
  It retries by itself. Check:  docker compose ps

Xmodesetting step says "No card detected"
  Run  python3 scripts/host_probe.py  on the host, then press Connect now.
  "Permission denied" means your user cannot open /dev/dri.

A program does not appear in its xlab window
  xlab.sh waits about a minute, then prints the program's last messages.
  scripts/xlab.sh log  shows every step. If it says that the program opened
  on your desktop, close it there and try again.

A program ends without a window
  xlab.sh prints the line that explains it best. The whole output is in the
  file that it names. dnfdragora hides what its package service answered, so
  xlab.sh asks that itself.  scripts/xlab.sh compare PROGRAM  tries a program
  on your own desktop as well: if it does not open there either, XLibre 25.3 is
  not the cause.

"Unlock Login Keyring" appears in a window
  Chrome and some others keep passwords in your login keyring. Each window has
  its own message bus, so it has to be unlocked there too. Type your login
  password, or press Cancel to go on without saved passwords. A test closes
  the box and never types anything.

"Firefox is already running, but is not responding"
  Press OK. Links now open in the browser on your desktop instead. A program
  that was open before this fix needs a restart:
    scripts/xlab.sh stop      then run it again. A program with
                              unsaved work asks you first; stop --now does not

Signing in from a program in an xlab window
  The sign-in page opens in the browser on your desktop. The clipboards are
  separate, so if the program shows a code, type it, or copy it there and
  run  scripts/xlab.sh copy-out  before you paste it.
  If VS Code is open on your desktop as well, close that copy first, or the
  answer from the browser goes there.

VS Code or a browser opens without your settings
  A copy was already open on your desktop, so the window got a profile of
  its own, in ~/.local/share/xlab. To use your settings, close the desktop
  copy first.

xlab.sh sixel opens another terminal
  Yours cannot show pictures, so it opens one from the container. Over ssh,
  use a terminal that can, such as Konsole, foot or WezTerm.

3D is slow in these windows
  OpenGL 4.5 and Vulkan work, but the processor draws them, not your graphics card. A
  window that was open before this was added needs a restart.

"address already in use", or "port is already allocated"
  The message names the port, 8080 (page) or 8000 (storage). See which
  program has it:   ss -ltnp 'sport = :8080'    or    docker ps
  Another port for the page:   python3 scripts/page_port.py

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
  scripts/xlab.sh             use 25.3.0 with your own programs
  scripts/control.py          the helper behind the page's buttons
  scripts/nodes.py            your other computers, through ssh
  scripts/messages.py         what a computer and its programs say, word for word
  scripts/links.py            which programs talk to other nodes, and how much
  scripts/history.py          the memory of the task manager: data/history.db
  scripts/tasks.py            what runs on a computer, and ending or pausing it
  scripts/gpu_use.py          the graphics card for each process; from
                              gputaskman by Scott Hanselman, MIT license
  scripts/screen.py           shows a node's desktop to the page, with its sound
  scripts/node_agent.py       what it runs there; nothing is installed
  scripts/menus.py            lists programs and settings with pictures
  scripts/test_nodes.py       tests for these
  scripts/test_control.py     tests whom that helper obeys
  scripts/windows.py          lists and arranges windows, used by control.py
  scripts/close_windows.py    asks windows to close, used by xlab.sh
  scripts/menu_entry.py       menu entries, used by xlab.sh menu
  scripts/press_keys.py       presses keys in a window, used by xlab.sh test
  scripts/program_tests.py    keeps the results of xlab.sh test
  scripts/test_xlab.sh        tests for the decisions that xlab.sh makes
  scripts/ship.sh             apply a patch, test it, publish it
  scripts/xlibre_deps.sh      install or remove XLibre on Fedora. This
                              replaces your X server. Read it first.
                              To undo from a text console (Ctrl+Alt+F3):
                              ~/xlibre-rollback.sh


PRIVACY

data/program_tests.json holds small pictures of the programs you tested.
data/host_probe.json describes your hardware, lists the programs in your
menus and names this folder and your login. Both are ignored by git and are
served only on 127.0.0.1.


SOURCES

  https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
  https://github.com/X11Libre/xserver/tree/xlibre-xserver-25.3.0
  https://developer.chrome.com/blog/local-network-access
  https://support.mozilla.org/en-US/kb/control-personal-device-local-network-permissions-firefox
  https://www.sqlite.org/fts5.html
