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

Then open a program on 25.3.0. The first time builds the servers, which takes 2 to 20 minutes.

| I want to | Command |
| --- | --- |
| try a program | `scripts/xlab.sh run try kate` |
| open a file with the program I normally use | `scripts/xlab.sh open ~/photo.jpg` |
| find out which of my programs work | `scripts/xlab.sh test all` |
| use a program on 25.3.0 every day | `scripts/xlab.sh menu kate` |
| keep two things apart (windows, keys, clipboard) | `scripts/xlab.sh run work kate` and `scripts/xlab.sh run private firefox` |
| carry copied text in or out | `scripts/xlab.sh copy-in` / `copy-out` |
| run a program inside a terminal, also over ssh | `scripts/xlab.sh sixel kate` |
| see what happened, and why something failed | `scripts/xlab.sh log` |
| close the windows; programs may ask to save | `scripts/xlab.sh stop` |

Step 1 of the page builds these commands for you, shows what is running, and keeps a picture of every tested program.
A test only shows that a program opens and draws something. Whether it works well is for you to say, on the page.

## Where we are

As of 2026-12-27.

**Works**
- Programs run on the real 25.3.0 release, built from its tag, in resizable windows or inside a terminal.
- `test all` covers every program in the menus, except those that belong to the desktop itself.
- Links, sign-in pages, password questions, crashes and unsaved work are handled, and each failure says why.
- Every update passes 17 checks before it counts as done, on the local copy and on the live site. Evidence is in [notes/](notes/).

**Known limits**
- The processor draws all 3D, not the graphics card. Blender, games and video are slow.
- Xnamespace, the new way to separate programs inside one server, is shown but not used: GTK 3 programs stop with
  `BadAccess` in it on 25.3.0. Each window is a server of its own instead.
- Xmodesetting needs the real display, so it is only planned here, not run.
- It separates windows, keys and clipboards. It is **not** a sandbox for malware: programs run as you, with your files.

**Known program problems**

| Program | What happens | What to do |
| --- | --- | --- |
| mpv | crashes when it tries to draw straight to the card (`drm_egl_init`, then the Mesa library) | `--vo=x11`; `xlab.sh` adds it after a test has seen the crash |
| dnfdragora | ends without a window and hides its own error | the log now shows the error. Fedora has [similar reports][dnfdragora] about D-Bus, outside XLibre as well |
| gparted | stops your disks from being mounted while it runs | close it normally; `scripts/xlab.sh leftovers` checks |

## How we got here

| When | What | What it taught |
| --- | --- | --- |
| 25 Dec, midday | A page that explains the four new features | An explanation alone does not tell you whether *your* programs work |
| 25 Dec, evening | Four experiments on one slow request, saving a note | Writing it safely to disk took 257 of its 259 ms. The web framework was not to blame |
| 26 Dec, morning | Labs checked against upstream source; the real 25.3.0 servers in a container | Models drift. Compare them with the real program |
| 26 Dec, midday | `xlab.sh`: your own programs on 25.3.0 | The question changed from "how fast?" to "can I use it?" |
| 26 to 27 Dec | Tests with pictures, menu entries, clipboard, files, passwords, crash reports | Almost every fault came from the space between programs: launchers, message buses, keyrings, helpers |

Four rules came out of the mistakes on the way:

1. **Judge a program by its window**, not by its process. `code` ends at once and still works.
2. **A window is not success either.** It can be a password box, a start-up picture, or empty.
3. **Show the reason, not the last lines.** The useful line is often not the last one.
4. **Close programs the way a person does**, so that they can save and undo what they changed.

## What this project is for

*Research question.* Which programs that one person relies on keep working when the display server changes from the
installed XLibre to 25.3.0, and what does it take to use them there every day?

*Method.* Change one variable. The programs, files, settings and kernel stay the same; only the X server differs. Each
program runs on a nested server built from the release tag, with its own key, message bus and clipboard. A run is scored
automatically (window, pixels, exit code, crash trace) and then by the person who uses the program.

*What can mislead.*
- A nested server is not a full desktop: no direct access to the card, and another window manager.
- "It opened" is weaker than "it works".
- A failure is only the server's fault if the same program works on the installed server. The tests do not check that
  yet, which is why it comes first below.

*Related work.* [x11docker][x11docker] also uses extra X servers to keep programs apart, and warns that programs on one
shared server can read each other's keys. It puts the *program* in a container; here the *server* is in the container and
the program stays yours. [Xpra][xpra] shows single remote programs as normal windows.

## What comes next

In order of value for the question above. None of this is built yet.

| | Improvement | Why |
| --- | --- | --- |
| 1 | **Compare with your own server.** Run each failing program on a nested copy of the installed version too | Separates "broken by 25.3.0" from "broken anyway" (mpv, dnfdragora) |
| 2 | **Score what a program can do**, not only that it opens: type, open a menu, save, through the accessibility tree | Turns "opened" into "usable" |
| 3 | **Ready-made server image** from GitHub Actions, with a signed [build attestation][attest] | Replaces the 2 to 20 minute build by a download that can be verified |
| 4 | **Graphics card in the windows** through [VirtualGL's EGL back end][vgl], which needs no second X server | Blender and video at useful speed. May not suit every program |
| 5 | **Windows without a frame**, as Xpra's seamless mode does | Programs sit on the desktop like any other |
| 6 | **One systemd scope per program** ([systemd-run][scope]) | Finds and ends every process of a program, also those that start their own session |
| 7 | **Push instead of polling**: the page asks every 3 s today | Faster and quieter |
| 8 | **Split `xlab.sh` and test it** with [Bats][bats] and ShellCheck on every push | 800 lines of Bash are tested only by running them |

## Work on it

```bash
node scripts/test_xnamespace_logic.mjs                      # the labs' logic
npm ci && npm run build                                     # the page
LOCAL_URL=http://127.0.0.1:8080/ npx playwright test        # the page in a browser
```

`scripts/ship.sh` applies a patch, runs every check, publishes, and restores the old files if a check fails before the
commit. [README.txt](README.txt) lists the other scripts, what is stored on your computer, and how to undo things.

[changes]: https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
[x11docker]: https://github.com/mviereck/x11docker
[xpra]: https://github.com/Xpra-org/xpra
[dnfdragora]: https://bugzilla.redhat.com/show_bug.cgi?id=2299679
[attest]: https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations
[vgl]: https://github.com/VirtualGL/virtualgl
[scope]: https://www.freedesktop.org/software/systemd/man/latest/systemd-run.html
[bats]: https://bats-core.readthedocs.io/
