# XLibre 25.3 Guided Explainer

Try XLibre 25.3.0 with **your own programs**, in ordinary windows, before you put it on your desktop.
Your desktop keeps its own X server the whole time.

**Live site:** <https://swipswaps.github.io/xlibre-25-3-explainer/> · **Full manual and troubleshooting:** [README.txt](README.txt)

> XLibre 25.3.0 is the first beta of its series, released on 2026-12-21. Upstream expects two more betas before a
> stable release ([25.3 changes][changes]).

## How to use it

You need Linux with an X11 desktop, Docker, Python 3 and Bash.

```bash
git clone https://github.com/swipswaps/xlibre-25-3-explainer.git
cd xlibre-25-3-explainer
python3 scripts/host_probe.py       # looks at your computer; the result stays on it
docker compose up -d --build        # the page and its storage
xdg-open http://127.0.0.1:8080/     # port taken? put FRONTEND_PORT=8081 before "docker compose"
```

Then run `scripts/xlab.sh control`. It opens the page with a control desk that works directly:

- **One box for everything.** Type part of a name and press Enter: a program, setting, tool, open window, file or command.
  `/` goes to the box, the arrow keys choose.
- **Pins.** The star puts anything at the top. Keys `1` to `9` start it.
- **Screens.** Each 25.3.0 window is a screen. Bring screens and their windows to the front or back, hide, zoom or close them.

- **Nodes.** Your other computers, behind the same buttons. See [below](#your-other-computers).

To open it from your desktop's menu, use the tool "Put this desk in my menu". On the public site the same buttons copy the
command instead.

Or open a program from a terminal. The first time builds the servers, which takes 2 to 20 minutes.

| I want to | Command |
| --- | --- |
| use buttons instead of commands | `scripts/xlab.sh control` |
| try a program | `scripts/xlab.sh run try kate` |
| open a file with the program I normally use | `scripts/xlab.sh open ~/photo.jpg` |
| find out which of my programs work | `scripts/xlab.sh test all` |
| check that typing and saving work in my text editors | `scripts/xlab.sh test editors` |
| know whether 25.3.0 is to blame for a failure | `scripts/xlab.sh compare` |
| use a program on 25.3.0 every day | `scripts/xlab.sh menu kate` |
| keep two things apart (windows, keys, clipboard) | `scripts/xlab.sh run work kate` and `scripts/xlab.sh run private firefox` |
| carry copied text in or out | `scripts/xlab.sh copy-in` / `copy-out` |
| run a program inside a terminal, also over ssh | `scripts/xlab.sh sixel kate` |
| see what happened, and why something failed | `scripts/xlab.sh log` |
| close the windows; programs may ask to save | `scripts/xlab.sh stop` |

Step 1 of the page builds these commands for you, shows what is running, and keeps a picture of every tested program.

A test climbs as far as it safely can. Each level proves more than the one before:

| Level | What is checked | For |
| --- | --- | --- |
| opened | a real window with a picture in it, not a password box or a start-up picture | every program |
| answers | the picture changes after F10 or Shift+Tab, and does not change by itself | programs that do not run as administrator |
| saves | a typed sentence is in the saved file, exactly once, and the rest of the file is as it was | nine common text editors and LibreOffice Writer, with empty settings and a file made for the test |

Whether a program works *well* is for you to say, on the page.

### Your other computers

```bash
scripts/xlab.sh control nodes desk=10.0.0.2 attic=me@10.0.0.3 shed=10.0.0.4,via=attic
```

Choose a node at the top of the desk, and everything below is about that computer: its programs, its settings, the windows
on its screen, its load, memory and disk. The second row says where the window opens. Each end can be any node:

| Runs on | Window opens on | Without the page |
| --- | --- | --- |
| another node | this desktop | `scripts/xlab.sh node open attic here kate` |
| this computer | the desktop of another node | `scripts/xlab.sh node open here attic kate` |
| another node | the desktop of a third one | `scripts/xlab.sh node open attic shed kate` |
| another node | its own desktop | `scripts/xlab.sh node run attic kate` |
| another node | a 25.3.0 screen here | `scripts/xlab.sh node show attic try kate` |
| another node | nowhere: what it prints is shown here | `scripts/xlab.sh node text attic df -h` |

**See its desktop** shows the whole desktop of a node in the page, live. "Use mouse and keyboard" lets you work there, also
in windows that are open already. "Type what I copied" types your clipboard there. **Copy files** copies a file or folder
between any two nodes, and never replaces one: `scripts/xlab.sh node copy attic:notes.txt here:Documents`. **Terminal
there** comes back to the same session after a dropped connection, if `tmux` is installed on that node.

"Put this desk there" installs this project on a node, so that you can manage all nodes from any of them.

- It uses ssh with your own keys. Nothing listens on the network because of it, and nothing is installed on a node to manage it.
- "Set up sign-in" opens a terminal in which ssh itself asks you. No password passes through the page.
- An unknown server key is never accepted silently. If the key of a node changes, nothing is sent and the desk says so.
- A node needs an ssh server and Python 3. To show its windows here it also needs `xauth`. Your list is in `~/.config/xlab/nodes.json`, not in this repository.
- Between two other nodes, everything goes through the computer that you sit at, so they need no keys for each other.
- A window needs its connection. It closes when the network drops for a minute or a computer in between sleeps, so save first.
- A window that is open already cannot move to another node, because X11 has no way to do that. Use it with "See its desktop".
- Whoever sits at that node sees what you do there. The view needs an X11 session; Wayland does not let other programs see the screen. It has no sound.
- Your browser keeps a few keys for itself, such as Ctrl+W. In Chromium, "Full screen" gives you most of them.
- A program on a desktop can see what is typed on all of it, from whatever node it comes. For one that you do not trust, use a 25.3.0 screen.
- Sound stays on the node that runs the program, and pictures are drawn without a graphics card, so video is slow.
- Whoever controls the desk can start programs on every node that you have signed in to.

The ideas come from [Detour][detour], an ssh client: one list of nodes, jump hosts, and a changed key that stops everything;
and from [Haven][haven], an Android app: a node's desktop and files inside the app that lists the nodes, and terminals that
survive a dropped connection. No code was taken from either, because their license, the AGPL, would then apply to this whole project.

### Who may press the buttons

A page cannot start programs, so `scripts/control.py` does it, and only while you want it: `scripts/xlab.sh control stop`
ends it. It listens on 127.0.0.1 only. Every request needs a random key and must come from your local page; the page
trades a code that works once for that key. Commands never pass through a shell. Other sites are refused, this
project's public site too. `scripts/test_control.py` checks each of these. What was started is in `xlab/control.log`, in
the folder that `$XDG_RUNTIME_DIR` names.

The desk follows ideas from the manual of [amiwm][amiwm], a window manager after the Amiga's: a stack of screens, windows
to front, back, hide and zoom, icons for what is hidden, a menu of tools with hotkeys, a box for a command. amiwm itself
cannot run these screens: it does not publish its list of windows in the [form that today's tools read][ewmh]. The desk contains no code from amiwm, whose
[license][amiwmlic] does not allow modified versions to be distributed without the author's consent.

## Where we are

As of 2026-12-27.

**Works**
- Programs run on the real 25.3.0 release, built from its tag, in resizable windows or inside a terminal.
- `test all` covers every program in the menus, except those that belong to the desktop itself.
- Links, sign-in pages, password questions, crashes and unsaved work are handled, and each failure says why.
- `compare` opens a failed program on your own X server too, and says whether 25.3.0 can be the cause.
- `test editors` types and saves in Kate, KWrite, Mousepad, GNOME Text Editor, gedit, xed, Pluma, Geany, FeatherPad
  and LibreOffice Writer. All ten passed on 25.3.0 in the Fedora 43 container this project is developed in. Your own results are on the page.
- The desk manages other nodes too, and a window can open on any node from any node. Tested between three Fedora 43 computers in containers, in every direction.
- The control desk at the top of the page starts and manages programs, tools and settings, through a helper on your computer.
- Every update passes 17 checks before it counts as done, on the local copy and on the live site. Evidence is in [notes/](notes/).

**Known limits**
- The processor draws all 3D, not the graphics card. Blender, games and video are slow.
- Xnamespace, the new way to separate programs inside one server, is shown but not used: GTK 3 programs stop with
  `BadAccess` in it on 25.3.0. Each window is a server of its own instead.
- Xmodesetting needs the real display, so it is only planned here, not run.
- The typing test uses the US keyboard layout that these windows start with. Your own typing follows your desktop's
  layout; that was checked once with a German one, outside this test.
- Whoever has the key of the control desk can start programs as you. See [who may press the buttons](#who-may-press-the-buttons).
- It separates windows, keys and clipboards. It is **not** a sandbox for malware: programs run as you, with your files.

**Known program problems.** So far `compare` has not traced any failure to 25.3.0.

| Program | What happens | What to do |
| --- | --- | --- |
| mpv | crashes when it looks for a graphics card (`drm_egl_init`, then the Mesa library). `compare`: the settings of these windows are the cause, not 25.3.0 | nothing; `xlab.sh` starts it with `--vo=x11` |
| dnfdragora | stops with a `DaemonError`, an error from its package service. `compare`: it does not start on the installed X server either | not a matter of XLibre. Fedora has [similar reports][dnfdragora] |
| gparted | stops your disks from being mounted while it runs | close it normally; `scripts/xlab.sh leftovers` checks |

## How we got here

| When | What | What it taught |
| --- | --- | --- |
| 25 Dec, midday | A page that explains the four new features | An explanation alone does not tell you whether *your* programs work |
| 25 Dec, evening | Four experiments on one slow request, saving a note | Writing it safely to disk took 257 of its 259 ms. The web framework was not to blame |
| 26 Dec, morning | Labs checked against upstream source; the real 25.3.0 servers in a container | Models drift. Compare them with the real program |
| 26 Dec, midday | `xlab.sh`: your own programs on 25.3.0 | The question changed from "how fast?" to "can I use it?" |
| 26 to 27 Dec | Tests with pictures, menu entries, clipboard, files, passwords, crash reports | Almost every fault came from the space between programs: launchers, message buses, keyrings, helpers |
| 27 Dec, afternoon (UTC) | `compare`: the same program on your own X server | A failure means nothing without a control |
| 27 Dec, after 17:00 (UTC) | The tests press keys, then type and save | Tab is text to an editor: the first version left a draft behind. A test must not change what it measures |
| 27 Dec, evening (UTC) | A control desk with real buttons | The first typing test knew nine editors, and its user had none of them. Look at the computer before choosing what to test |
| 27 Dec, evening (UTC) | One box, pins, changes shown at once | Asking every 3 s started a process for every screen each time. Now one watcher per screen sleeps until the X server reports a change |
| 27 Dec, night (UTC) | Other nodes through ssh | Send the program to the data: the part that runs on a node travels with each connection, so there is nothing to install or to keep up to date |
| 27 Dec, 20:00 (UTC) | A window from any node on any node | Choosing a node answered only "where does it run?". Where it shows is a second question, so it got a row of its own |
| 27 Dec, 21:00 (UTC) | A node's desktop in the page | A window cannot move, but its picture can. Asking for the next picture only after drawing the last one keeps a slow connection from lagging |

Five rules came out of the mistakes on the way:

1. **Judge a program by its window**, not by its process. `code` ends at once and still works.
2. **A window is not success either.** It can be a password box, a start-up picture, or empty.
3. **Show the reason, not the last lines.** The useful line is often not the last one.
4. **Close programs the way a person does**, so that they can save and undo what they changed.
5. **Test with things made for the test.** Never with your files, settings or profile.

## What this project is for

*Research question.* Which programs that one person relies on keep working when the display server changes from the
installed XLibre to 25.3.0, and what does it take to use them there every day?

*Claim to be tested.* For each program *p* and each task *t* that matters to its user, *t* gives the same result on 25.3.0
as on the installed server. One counterexample that repeats, and that a control pins on the server, refutes it. Passing
tests only make it more believable, and only for the tasks that were tried.

*Method.* Change one variable. The programs, files, settings and kernel stay the same; only the X server differs. Each
program runs on a nested server built from the release tag, with its own key, message bus and clipboard. A run is scored
automatically (window, pixels, exit code, crash trace) and then by the person who uses the program.

*What can mislead.*
- A nested server is not a full desktop: no direct access to the card, and another window manager.
- "It opened" is weaker than "it works". How a test decides, its *oracle*, sets which faults it can find
  ([Memon and others, 2003][oracle]). A picture is a weak oracle. The saved file is a strong one: it does not depend on
  colors, fonts or timing.
- Timing. In a study of 235 unreliable tests of user interfaces, [45% came from waiting wrongly][flaky]. The tests here
  wait for something to happen (a window, a changed file) wherever they can, up to a limit.
- Artificial keys come from [XTEST][xtest], not from your keyboard. X servers have had [layout faults there][xtestbug].
- A failure alone does not accuse the server. `compare` therefore adds two controls and changes one thing at a time, the
  idea behind [differential testing][difftest]:

  | On your own X server, | and with its normal settings | then the cause is |
  | --- | --- | --- |
  | works with the settings of these windows | not needed | 25.3.0, or running in a window |
  | does not work | works | the settings of these windows, for example no graphics card |
  | does not work | does not work | the program, or something else on the computer |

  What failed is tried twice. If it works the second time, the failure comes and goes and nothing is blamed.

*Related work.* [x11docker][x11docker] also uses extra X servers to keep programs apart, and warns that programs on one
shared server can read each other's keys. It puts the *program* in a container; here the *server* is in the container and
the program stays yours. [Xpra][xpra] shows single remote programs as normal windows.

## What comes next

In order of value for the question above. None of this is built yet.

| | Improvement | Why |
| --- | --- | --- |
| 1 | **A third control: the installed version in a window.** `compare` cannot yet tell 25.3.0 from running in a window | Needed before a fault is reported upstream |
| 2 | **Strong checks for more programs**: VS Code, browsers, spreadsheets. Menus and buttons through the accessibility tree, as [dogtail][dogtail] does | Turns "opened" into "usable" for more programs |
| 3 | **Ready-made server image** from GitHub Actions, with a signed [build attestation][attest] | Replaces the 2 to 20 minute build by a download that can be verified |
| 4 | **Graphics card in the windows** through [VirtualGL's EGL back end][vgl], which needs no second X server | Blender and video at useful speed. May not suit every program |
| 5 | **Windows without a frame**, as Xpra's seamless mode does | Programs sit on the desktop like any other |
| 6 | **One systemd scope per program** ([systemd-run][scope]) | Finds and ends every process of a program, also those that start their own session |
| 7 | **Push instead of polling** for the test results in step 1, which ask every 3 s. The control desk no longer does | Faster and quieter |
| 8 | **Split `xlab.sh`**, and run ShellCheck on every push | The tests cover its decisions, not the windows |

## Work on it

```bash
node scripts/test_xnamespace_logic.mjs                      # the labs' logic
bash scripts/test_xlab.sh                                   # how xlab.sh judges; most cases were once a mistake
npm ci && npm run build                                     # the page
LOCAL_URL=http://127.0.0.1:8080/ npx playwright test        # the page in a browser
```

`scripts/ship.sh` applies a patch, runs every check, publishes, and restores the old files if a check fails before the
commit. It takes a patch and its SHA-256. A patch that arrived incomplete is refused before anything changes. [README.txt](README.txt) lists the other scripts, what is stored on your computer, and how to undo things.

[changes]: https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
[x11docker]: https://github.com/mviereck/x11docker
[xpra]: https://github.com/Xpra-org/xpra
[dnfdragora]: https://bugzilla.redhat.com/show_bug.cgi?id=2299679
[dogtail]: https://github.com/vhumpa/dogtail
[detour]: https://github.com/INotSleep/Detour
[haven]: https://github.com/GlassHaven/Haven
[amiwm]: https://github.com/sdomi/amiwm
[ewmh]: https://specifications.freedesktop.org/wm-spec/latest/
[amiwmlic]: https://github.com/sdomi/amiwm/blob/master/LICENSE.md
[oracle]: https://obj.umiacs.umd.edu/papers_for_stories/MemonASE2003.pdf
[flaky]: https://arxiv.org/pdf/2103.02669.pdf
[xtest]: https://www.x.org/releases/current/doc/libXtst/xtestlib.html
[xtestbug]: https://gitlab.freedesktop.org/xorg/xserver/-/issues/1155
[difftest]: https://en.wikipedia.org/wiki/Differential_testing
[attest]: https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations
[vgl]: https://github.com/VirtualGL/virtualgl
[scope]: https://www.freedesktop.org/software/systemd/man/latest/systemd-run.html
