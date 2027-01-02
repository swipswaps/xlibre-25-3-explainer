# XLibre 25.3 Guided Explainer

Try XLibre 25.3.0 with **your own programs**, in ordinary windows, before you put it on your desktop.
Your desktop keeps its own X server the whole time.

**Live site:** <https://swipswaps.github.io/xlibre-25-3-explainer/> · **Every command:** [README.txt](README.txt)

- **Start:** [Install it](#install-it) · [How to use it](#how-to-use-it) · [Your other computers](#your-other-computers)
- **Something is wrong:** [while installing](#while-installing) · [while using it](#while-using-it)
- **The project:** [How we got here](#how-we-got-here) · [Where we are](#where-we-are) · [What it is for](#what-this-project-is-for) · [What comes next](#what-comes-next) · [Sources](#sources)

> XLibre 25.3.0 is the first beta of its series, released on 2026-12-21. Upstream expects two more betas before a
> stable release ([25.3 changes][changes]).

## Install it

**What it needs**

| | What for |
| --- | --- |
| Linux with an X11 desktop | your programs open in windows on it |
| [Docker][s-docker] with its Compose plugin | the page, its storage, and the 25.3.0 servers. Nothing of them is installed on your system |
| Python 3.9 or newer, Bash, Git | the scripts |
| about 1 GB of disk, and the Internet while it builds | 667 MB for the servers, 220 MB for the storage, 75 MB for the page |
| two ports of this computer, usually 8080 and 8000 | the page and its storage. If one is taken, the next free one is used. Both listen on 127.0.0.1 only, so no other computer reaches them |

**With one command.** It checks what is there, gets the project, starts it, waits until it answers, opens the page and builds the 25.3.0 servers:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/swipswaps/xlibre-25-3-explainer/main/install.sh)"
```

The same from a copy of your own, which you can read first:

```bash
git clone https://github.com/swipswaps/xlibre-25-3-explainer.git && bash xlibre-25-3-explainer/install.sh
```

- **It never uses `sudo` and asks nothing.** If Docker or Git is missing, it prints the commands for your system (Fedora, Ubuntu, Debian) and stops before it changes anything. Do these, then run the same command again.
- **The same command updates it**, and takes seconds if there is nothing new. Without the Internet it starts what is here. Your notes, results, history and port stay. If the new version cannot be built, the old one goes on running.
- **An error says what to do.** It shows the lines around the error. Every step has its time and result in a log in `~/.cache/xlab`.
- `--check` only looks. `--uninstall` removes it, but not your notes. `--version NAME` takes a tag or commit. `--port`, `--dir`, `--from`, `--no-servers`, `--no-open` and `--rebuild` are explained at the top of [install.sh](install.sh). With curl, options go after a name: `bash -c "$(curl …)" xlab --check`.
- One command cannot give you an administrator's rights, a new login after you joined the group `docker`, or an X11 desktop. Without a desktop the page still works.

The rest of this chapter is the same by hand.

Docker on Fedora, from [Docker's own instructions][s-docker]. If another Docker is installed already and works, keep it:

```bash
sudo dnf config-manager addrepo --from-repofile https://download.docker.com/linux/fedora/docker-ce.repo
sudo dnf install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker $USER       # then log out and in again
```

The last line lets you use Docker without `sudo`. It also gives your login the rights of an administrator ([Docker says so][s-dockergroup]), so do it only on a computer of your own.

**The project itself**

```bash
git clone https://github.com/swipswaps/xlibre-25-3-explainer.git
cd xlibre-25-3-explainer
python3 scripts/host_probe.py       # looks at your computer; the result stays on it
docker compose up -d --build        # the page and its storage
scripts/xlab.sh build               # the 25.3.0 servers, once: 2 to 20 minutes
scripts/xlab.sh control             # opens the page, with working buttons
```

**Did it work?**

```bash
docker compose ps                               # both "Up", the backend "(healthy)"
docker compose port frontend 80                 # the address of the page
curl -fsS "http://$(docker compose port frontend 80)/api/health"      # {"status":"ok", ...}
```

**Another port for the page:** `python3 scripts/page_port.py 8081`, then `docker compose up -d`. It is kept in `.env` for the next time too.

**Update:** `git pull --ff-only`, `docker compose up -d --build`, then `scripts/xlab.sh control`. Your notes, results and history stay.

**Remove it**

```bash
scripts/xlab.sh stop                            # closes the windows; programs may ask to save
scripts/xlab.sh control stop                    # ends the helper
scripts/xlab.sh menu                            # lists what you added to your menu; "menu --remove NAME" takes it out
docker compose down --rmi local                 # the page, its storage program and their images
docker image rm xlibre-lab                      # the 25.3.0 servers
```

Then delete this folder. Your notes, test results and history are in its `data/`. Outside it are only your list of nodes in `~/.config/xlab`, and
in `~/.local/share/xlab` the profiles of programs that ran beside a copy on your desktop. Nothing described here changes your X server. Only `scripts/xlibre_deps.sh` does, if you ran it; [README.txt](README.txt) says how to undo that.

## How to use it

**The first five minutes**, after [installing](#install-it):

1. `scripts/xlab.sh control` opens the page with working buttons. It says "[SUCCESS] that page is connected" when they work.
2. Press `/`, type part of the name of one of your programs, for example `kate`, and press Enter.
   A window opens, and the program in it runs on XLibre 25.3.0.
3. Use the program as always, with your own files. Then say in step 1 of the page whether it works.
4. `scripts/xlab.sh test all` tries the rest of your programs by itself, and `scripts/xlab.sh log` tells what happened.
5. `scripts/xlab.sh stop` closes the windows. Programs may ask to save first.

**How the page is laid out.** From above, always in the same place:

1. **Runs on**: your computers. The chosen one is blue; its load, memory and disk stand below.
2. **One line that says what needs you**, the worst first: a node that cannot be reached, a way without a reserve, a network card that fails or keeps dropping out,
   a disk that is 90 % full. "Show it" goes there. "Hide for a day" puts it aside; it stays listed under Network. If nothing needs you, it says so.
3. **The box** and your pins.
4. **One view at a time**: "Programs and windows", "Desktop of …" for another node, "Task manager", "Network". The page remembers which one you used last.
   With the keyboard: Tab to the views, the arrow keys to go along them, Enter to open one.
5. **Learn and test XLibre 25.3.0**, folded while the desk works: the seven guided steps, the labs and the self-check.

What it offers:

- **One box for everything.** Type part of a name and press Enter: a program, setting, tool, open window, file or command.
  `/` goes to the box, the arrow keys choose.
- **Programs by kind**, named as in the menu of a desktop, and "Not tested yet": what you never tried on 25.3.0, with the button that tries the next 6.
- **Pins.** The star puts anything at the top. Keys `1` to `9` start it.
- **Screens.** Each 25.3.0 window is a screen. Bring screens and their windows to the front or back, hide, zoom or close them.
- **Task manager.** What runs on any node or on all of them, with buttons to end, pause or slow it; as a table, in 3D, and over time with every error word for word.
- **Network.** Every way to every node in time, each network card step by step, and buttons to connect one again. See [below](#the-network-in-one-picture).
- **Nodes.** Your other computers, behind the same buttons, with their desktops and sound. See [below](#your-other-computers).

To open it from your desktop's menu, use the tool "Put this desk in my menu". On the public site the same buttons copy the
command instead, because a website may not start programs on your computer.

**Your own copy inside the public site.** `scripts/xlab.sh control site` opens the [live site][live] and shows your copy, from
`http://127.0.0.1`, inside it with working buttons. "Show my own copy here" on the site shows it too, but its buttons work
only after the command. The browser
asks once whether the site may reach this device: choose Allow. Only a browser on your computer can show it; for everybody else
the site stays the public one.

Everything also works from a terminal:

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
| know whether a window can go from each node to each other one | `scripts/xlab.sh node check` |
| test every way to my other computers | `scripts/xlab.sh node ways` |
| know why the live picture of a node is slow | `scripts/xlab.sh node audit` |
| know how smooth it would be right now, without a look at that desktop | `scripts/xlab.sh node try` |
| know how smooth it is now and was the last times, and what was different before | `scripts/xlab.sh node picture`, or `node picture attic` for one |
| know what holds a computer up: which program, and what it waits for | `scripts/xlab.sh node why`, or `node why attic` for one. If a program there was started from another node, it says from which one, and by which program there |
| know whether the graphics card of a computer can unpack films, and what is missing for that | `scripts/xlab.sh node film`, or `node film attic` for one |
| let Firefox ask web sites for films that the graphics card can unpack (H.264), and take that back | `scripts/xlab.sh node film attic h264`, and `off` instead of `h264` |
| have it proven | `scripts/xlab.sh node prove attic` for those that use most, or with a PID for another one |
| limit, restart or pause a program there | `scripts/xlab.sh node task attic limit50 PID`, or `restart`, `pause`, `slower`, `unlimit` |
| switch on a monitor that is in standby | `scripts/xlab.sh node wake attic` |
| repair or update a program there | `scripts/xlab.sh node package attic reinstall mpv`, or `upgrade` |
| see which step of a network card fails, on any of them | `scripts/xlab.sh node radios` |
| connect a card again | `scripts/xlab.sh node radio attic connect wlp1s0` |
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

**Desktop of …**, a view of the page once a node is chosen, shows its whole desktop, live, with its sound. "Use mouse and keyboard" lets you work there, also
in windows that are open already. **Copy and paste** then work between both: Ctrl+C there and Ctrl+V here, or the other way round; in a terminal
Ctrl+Shift+C and Ctrl+Shift+V. Text only, up to 1,000,000 bytes. "Get what was copied there" fetches it without mouse and keyboard.
"Type what I copied" types it instead, for programs that do not paste. **Hear its sound** plays only the sound,
for example for a window from that node that is open here; it is packed with Opus and takes about 0.1 Mbit/s. On a slow connection, video comes as a film (VP9, or VP8 from a slow computer) instead of single
pictures; the node chooses. The pictures travel in encrypted single packets (UDP) beside the ssh connection, so that one lost packet does not hold up all the others; where such packets do not come
through, all goes through ssh. The sound travels the same way, and each packet brings the piece before it once more. While you only watch, each picture is shown up to 0.7 s later than it could be, and the sound with it, so that hold-ups of a Wi-Fi do not show; with mouse and keyboard, at once.
The line below the picture says what holds it back: the way there, that computer, or this browser, and how often the picture stood still. It also says why: nothing changed on that screen either, that computer made no picture, the pictures came late, or this browser had no time.
`scripts/xlab.sh node picture` lists how smooth it is, if the desktop is open now, and how smooth it was the last times, and what was different on days when it was better: what the way carried, and which network cards were connected.
`scripts/xlab.sh node try` sends a made-up video from each node four times for 14 s, in turn in single packets and through ssh alone, and says how smooth each was and what the programs there waited for meanwhile. Where somebody looks at the desktop now, it measures nothing, unless you name that node. Nothing shows on that desktop.
**Why is it slow?** measures both computers in the same seconds, how much each way between them carries, how fast the Wi-Fi cards are
meanwhile, and says what the history knows about the last 24 hours; in a terminal
`scripts/xlab.sh node audit`. If another way carries at least 1.3 times as much, the live picture takes it from then on. **Copy files** copies a file or folder
between any two nodes, and never replaces one: `scripts/xlab.sh node copy attic:notes.txt here:Documents`. **Terminal
there** comes back to the same session after a dropped connection, if `tmux` is installed on that node.

**What holds it up?**, at the top of the task manager, looks at every process for six seconds, and says what programs had to wait for (a processor, the
disk, memory), who used it most, and who stood still. That names a suspect. **Prove it** makes the experiment: 4 s before, 4 s with that program paused, 4 s
with it again. It counts as proven only if the waiting stops and comes back. Whatever happens meanwhile, even if the connection breaks, the program goes on
afterwards. A program in a terminal is held without a signal, so that its shell does not take the terminal away from it. For the disk it also says what a program used it for,
by the names of its threads: Firefox names them "Cache2 I/O" or "sqldb:", for example. Then you can let others go first, **limit** it to a quarter, a half or one processor, pause, **restart** or end it, and after each step the same is
measured again, so you see whether it helped. When programs on a node wait for much of a minute, the control desk looks by itself, says so at the top, and
writes the cause into the history, since afterwards nobody can find it out. **Is it damaged or out of date?**, in the row of a program, compares its files with its
package, and tells whether it still runs an old version after an update. It never limits, pauses or ends anything without you.

**Task manager** shows what runs on this computer, on the chosen node, or on all nodes in one table: processor, memory and graphics card,
each program as one row or every process. Choose a row to see its command and to end it, end it by force, pause it, let it go on, or make it
let others go first. Tick several, on any nodes, to do it with all of them at once. If the program has windows, bring them to the front or close them,
which is the gentle way, because the program can ask you to save; and open the same program on another node. "Compare from now" shows which programs start,
end, or take more memory from that moment. **grows** marks a program that takes more memory all the time for at least a minute, not in one jump. A click on a column sorts; the box finds a name, user, number or part of a command. In a terminal: `scripts/xlab.sh node tasks attic`,
and `scripts/xlab.sh node task attic end 1234`, with `here` for this computer. `scripts/xlab.sh node tasks` without a name shows the six busiest programs of every node.

The same in pictures, from a history that your computer records in an SQLite file:

- **3D** ([three.js][threejs]): each node is a square, each program a tower. Its ground is its memory ([treemap][s-tree]), its height the work of the processors. Red with ✖ had errors in the last
  10 minutes, yellow with ⚠ warnings. Choose a tower to read what it said and to control it. The slider goes back in time, and **Play** shows the chosen time in half a minute.
- **Connections** ([d3][d3js]): which program on one node talks to which one on another, over TCP, now or on average over a time; each line as thick as it carries data. Choose a line to read what the programs
  at both ends said, and to control them. In 3D the same are arcs between the towers. Only counters of the kernel are read ([ss][s-ss]), never what is sent. What goes to the Internet is only added up for each program: no address of it is stored.
- **History and messages** ([d3][d3js]): processors, memory and messages of all nodes on one time line. Drag over a time to see what used the processors then and what was said; click a moment for
  "All messages around it". Under each message: copy it, see what else happened then, or go to its program with its buttons.
  "Go to the most" jumps to the moment with the most work or memory of each node; ▲ and ▼ compare a program with the same length of time before.
- **What comes again and again** is the first list there: each service that says something five times or more, with its words, how often, and when. If something fails that way, a red line above
  the table says so. "What is it?" shows what [systemd][s-sctl] knows of that service on its node: what it runs, what starts it, and its last lines. Services of yours can be stopped, switched off and on, and started again from
  there, on any node; if a timer starts it, that is the timer. For those of the system you get the command, because an administrator has to do it. If a message names the address of one of your nodes,
  the row says which, and which programs there were seen with a connection.
- A text that begins with "Error" counts as an error, also when its program sent it as an everyday message; the row then says "sent as info".
- **Word for word.** Messages come from the [journal][s-journal] of each node (the system, services, and programs of your desktop), `~/.xsession-errors`, and the errors and warnings of the X server's log.
  Alike ones that differ only in numbers are one row with a count; a tick shows each by itself. Files have no levels, so there the level is guessed and says so.
- **Record all the time** goes on when no page is open. Otherwise processors and memory are recorded while the task manager is open; errors and warnings of the last 24 hours come from the journals in any case.

In a terminal: `scripts/xlab.sh node messages` for the newest errors and warnings of every node, `scripts/xlab.sh node messages attic 50` for more of one, and
`scripts/xlab.sh node cost` for what the task manager itself costs each node, measured there.

"Put this desk there" runs the same [install.sh](install.sh) on a node, so that you can manage all nodes from any of them.
`scripts/xlab.sh node setup NAME --check` only says what is missing there.

- It uses ssh with your own keys, and nothing is installed on a node to manage it. Nothing listens on the network, with one exception: while the desktop of a node is shown, each end has one UDP port, any free one.
  What arrives there counts only if it was signed with a key that is made up for this one view and travels inside ssh (AES-GCM, `scripts/packets.py`). It needs no open port in a firewall, since both ends begin to send.
- "Set up sign-in" opens a terminal in which ssh itself asks you. No password passes through the page.
- An unknown server key is never accepted silently. If the key of a node changes, nothing is sent and the desk says so.
- A node needs an ssh server and Python 3. Your list is in `~/.config/xlab/nodes.json`, not in this repository.
- **Windows travel inside one ordinary ssh command** (`scripts/relay.py`), not through the forwarding of the ssh server. So `X11Forwarding no`, which `ssh-harden.py` of opencode-deepseek-jev sets, may stay.
  The key of a desktop never leaves its computer: the other side gets one that is made up for this one window. `scripts/xlab.sh node check` tries every direction and opens nothing.
- Between two other nodes, everything goes through the computer that you sit at, so they need no keys for each other.
- A window needs its connection. It closes when the network drops for a minute or a computer in between sleeps, so save first.
- A window that is open already cannot move to another node, because X11 has no way to do that. Use it in the view "Desktop of …".
- Whoever sits at that node sees what you do there. The view needs an X11 session; see [Troubleshooting](#troubleshooting) for Wayland. While something moves the picture is a little rough; what stands still becomes exact.
- The sound is what the speakers of that node play, never its microphone. It plays there too.
- "Full screen" shows the picture alone. The buttons lie on top of it for 3 seconds; the small tab at the top edge brings them back. If the other screen has another shape than yours, black bars stay at two sides, because the picture is never stretched or cut.
- Your browser keeps a few keys for itself, such as Ctrl+W. In Chromium, "Full screen" gives you most of them. There, hold Escape to leave it.
- A program on a desktop can see what is typed on all of it, from whatever node it comes. For one that you do not trust, use a 25.3.0 screen.
- In a window that opens on another node, pictures are drawn without a graphics card, so video is slow. The view "Desktop of …" is better for video.
- **Messages can hold private things**: names, addresses, parts of commands. They stay in `data/history.db` on your computer, which only you can read and git ignores, for at most 7 days. "Delete the history" empties it.
- The task manager has the rights of your login there. That holds for messages as well: on Fedora, administrators (group `wheel`) may read those of the whole system, others only their own. Processes of others are shown, but only their owner or an administrator can end them.
- It works only while you look at it. A number that another process has got meanwhile is never hit, because each one is held by its handle ([pidfd][s-pidfd]).
- A `?` for the graphics card means unknown, not 0. Intel cards before generation 8 (Ivy Bridge, Haswell) do not say it for each process; for those only the whole card is shown.
- Whoever controls the desk can start programs on every node that you have signed in to.

The ideas come from [Detour][detour], an ssh client: one list of nodes, chains of jump hosts, a changed key that stops everything, and a
stopped copy that leaves nothing half behind ([tested against it](#do-detours-ideas-work-here-a-test));
and from [Haven][haven], an Android app: a node's desktop and files inside the app that lists the nodes, and terminals that
survive a dropped connection. No code was taken from either, because their license, the AGPL, would then apply to this whole project.
The task manager follows [gputaskman][gputaskman] by Scott Hanselman. Its license, MIT, allows using its code, so how `scripts/gpu_use.py` reads the
graphics card for each process and finds its name, and how it tells steady growth from a jump, are adapted from it, with its notice in that file. "Compare from now" follows its `diff`, and the history the rules of its `record`: one whole record in each interval, a late one is not made up for, unknown is not 0. "Go to the most" follows the peak of its `replay`. It reads no messages, sees one computer and draws no 3D; those parts are of this project. gputaskman itself is for the terminal of one computer and does not end processes; its look inside AI models was not taken over.

#### Do Detour's ideas work here? A test

Tested on 28 December 2026 between three containers whose ssh servers forbid all forwarding. On the real nodes, both ssh servers did not pass windows on by themselves either.

| Idea | Before | Now |
| --- | --- | --- |
| Reach a node through another one | 2 of 4 ways worked: `ssh -W` needs the forwarding of the ssh server in between | 4 of 4, about 0.5 s each. An ordinary command on that node makes the connection |
| Chains of them | the second one was ignored | two and three in a row work, 0.6 s and 0.9 s |
| Two nodes, each reached through the other | accepted, and it never ended | refused when you add it |
| A copy that is stopped | 224 of 400 MB stayed there under the real name, and looked complete | nothing stays. It gets its name when all of it has arrived |
| A changed key stops everything | worked | works, for each node of a chain |
| One list of nodes | worked | works |

Not taken over: Detour's proxies (SOCKS5, WireGuard, VLESS), its import from other programs, and its access for AI agents.

#### Several ways to each node

A node often has more than one address: in the mesh, in the Wi-Fi at home, on a second radio. The desk knew only the one that you gave it, so it lost
a node when the mesh failed, although the node was still in reach. Now each node reports its addresses, and the desk tests them every ten minutes while a page is open.

- **When the usual address fails**, the next way that works is used by itself: first directly, then through another node. "Network" lists
  them, with what each one last said. In a terminal: `scripts/xlab.sh node ways attic`.
- **A node is its key, not its address.** Over each way, ssh compares the server's key with the one that you accepted for that node ([HostKeyAlias][s-ssh]). Another computer that has the address now is refused.
- **Without a router**, two nodes in the same Wi-Fi or on the same cable can still use their link-local IPv6 addresses, if ssh may be reached there.
- **The usual address comes back** after three good tests in a row, one each minute.
- **A way that comes and goes is avoided.** Each time it stops working counts 1000, and that halves every 15 minutes. From 2000 on it is taken only when no steady way works, until it is below 750.
  Three failures within some 20 minutes do that. This is how routers treat a route that flaps ([RFC 2439][s-flap]). Ways to a network card that keeps dropping out come last too.
- A change is a message like others, in "History and messages". What is open over the old way, such as a window or a copy, ends with it.
- If [opencode-deepseek-jev][jev] runs on a node, the desk shows what its Wi-Fi watchdog says, and its events are among the messages.
- **It notices early.** While somebody looks, a small ping goes over each direct way every 5 s. Three lost in a row on the way that is used, and all ways are tested at once with real
  sign-ins. Before, it waited until ssh gave up after 20 to 30 s. The rule, a number of packets that may be missed, is that of [BFD][s-bfd], with which routers notice a dead path.
- A lost ping alone changes nothing: the way that is used gets twice its usual time to prove itself first.
- A sign-in that takes 3 s or more says which step took the time; through another node, only one of 6 s or more. If all direct ways are slow in the same step, it is no fault of one network: one of the two computers is busy. That comes and goes, so while a page is open it is written under "What happened", with the load of both and when it ended.
- An address in a network that this computer, or the node in between, is not in now is shown as such. It says nothing about the node, so it is not counted as a failure.

By itself it changes no network: no radio, route or service. That stays with opencode-deepseek-jev.
Addresses are kept in `~/.config/xlab/ways.json` for a week, on your computer only. `node ways` without a name prints none, so that its output can be published.

#### The network in one picture

The view "Network" shows this computer and every node. A node without trouble is one line; click it to open it, and it stays as you left it. Ways that are only the reserve, and steady cards beside one in trouble, share one line until you press "Show all". It answers three questions in this order:

1. **Does anything need me?** The first lines say it, the worst first: a node that cannot be reached, one without a reserve, a card that fails. If nothing does, it is one green line.
2. **Since when?** Each way to a node is a row on the same time line, from 15 minutes to 7 days. Green from below is what was answered, red from above what was lost, a blue line below is the way
   that was used then. Move the pointer over it to read the same moment in all rows. "Time there and back" shows delays instead. What was not measured stays empty.
3. **What is broken?** Each network card is on the same time line, with a yellow line for each moment in the last hour when it dropped out. Below, a card in trouble is a row of steps: on, joined, address, router, Internet. The first that fails is marked, with the reason in the words of NetworkManager.
   Below it is what the journal said about the cards in the last hour, counted and word for word.

**A card that works now can still be the problem.** It is called unstable when it keeps dropping out, by the same count as for the ways. So one drop is no alarm, and one good minute is no all-clear.
A card that is steady but heard only weakly (−78 dBm or less), or that has to send 26 of 100 packets again, is shown as working, with that remark. Both limits are those of opencode-deepseek-jev.

**Restoring.** At a Wi-Fi card that fails there are buttons: connect it again, look for networks, or let its saved networks connect by themselves again. If a saved network belongs to a card that is gone, as happens when a USB card is put into another port and gets another name,
"Let this card use it" gives it to the card that is there. NetworkManager [advises][s-nmname] against tying a network to a name that can change. Then:

- A card that works is left alone, and so is the one that this connection runs over, because the node would be cut off.
- Over ssh, NetworkManager wants an administrator for this ([Fedora's policy][s-nmpolicy]). A terminal opens then, in which `sudo` on that node asks you. The page never sees the password.
- It says "works again" only after the card has an address and its router or the Internet answers.
- opencode-deepseek-jev repairs by itself. These buttons are for what it leaves open; this project repairs no card on its own, because two that repair the same one would work against each other.

In a terminal: `scripts/xlab.sh node radios` for all, and `scripts/xlab.sh node radio attic connect wlp1s0`.

The names of the states, the rules that find causes in the journal, the reading of `iw` and the way to connect again are taken from `node-net-watchdog.py` of opencode-deepseek-jev, whose owner is the same. Three things are different here:

| | there | here |
| --- | --- | --- |
| a card works when | its router answers a ping | its router answers, or NetworkManager has [reached the Internet][s-nmconn] through it. Some routers ignore pings |
| causes are looked for in | the last 2 minutes of the whole journal, at most 1200 lines, because it looks all the time | the last hour, but only the lines of the kernel, NetworkManager and wpa_supplicant |
| a reserve that was switched off | stays off | is shown, with a button |
| a card is unstable | three lines of the journal in the last 2 minutes, and only the second card | a count that fades over an hour, for every card; lines within 30 s are one drop |

**Does it do its work, and what does it cost?** Measured on 28 December 2026 between containers on two processors, not on the real nodes:

| Question | Before | Now |
| --- | --- | --- |
| The used address is cut off. When does the node answer over another way? | 36 s | 11 to 16 s, six tries |
| It is cut off three times within 10 minutes. What then? | back to it after three good tests each time, to and fro | the third time the other way is kept, still after eight good tests of the usual address |
| Pings to 20 addresses, one round | nothing was measured | 0.5 ms of a processor every 5 s |
| Looking at the network cards of a node | nothing was seen | 17 ms of a processor a minute, with the real `nmcli` |
| Lines that a test leaves in the journal of the node | a connection without a sign-in for each address | sign-ins only. sshd also [counts][s-penalty] the others against the computer they come from |
| History, if all is recorded for 7 days: 12 ways, 9 cards | | 16 MB; a question about 7 days takes 0.15 s |
| Which node, since when, which step: what it takes to find out | three commands on each node | one click; the first lines say it |

**Is the page less cluttered now?** The page of the evening of 28 December before and after, in a browser window of 1280 × 900, with three containers as nodes:

| | Before | Now |
| --- | --- | --- |
| Height of the whole page, a node chosen | 2,226 dots | 1,085 dots |
| Height of the desk with network and task manager in use | 3,301 dots, one below the other | 1,106 dots for the task manager; 1,822 for the network with two cards in trouble |
| Copies of the block about ways, after opening and closing a desktop three times | 10. It was a fault: two parts of the page had the same key in React | 0 |
| "Which card is unreliable?" for a card that drops out every 97 s and works in between | "works" | the line at the top names it, and how often |

These numbers say that there is less to look past, not that it is easier to use.
The last row of the first table is a count of steps, not a study with people: nobody but its owner has used it. A mistake in its use was found by its own test: the numbers beside a line changed under the pointer,
the line moved, and the pointer was outside.

#### What is folded away, and why

Looked up on 28 December 2026 before changing anything. The rule that follows from it: fold away what is well, never what needs you.

| What tests with people say | What was done here |
| --- | --- |
| Much on a screen and bad order both cost time and cause errors, and bad order makes much worse ([Moacdieh and Sarter, 2017][s-clutter], eye tracking) | the buttons of the task manager are in three groups: which node, which view, options |
| Do not fold away what everybody needs ([GOV.UK][s-accordion]) | every trouble is written out at the top; a closed node still says how many ways work and cards are steady |
| What was opened or closed stays so, and several can be open at once ([Nielsen Norman Group][s-fold]) | the page remembers it for each node, in your browser; "Open all" and "Close all" |
| Titles and short texts are read early, long paragraphs often skipped ([Tableau, 2026][s-read], 16 readers) | the explanation of how a way is chosen stood below every node; now it is there once, folded |
| Tabs or folding? 14 of 27 people chose tabs, 13 folding ([Ohio State University][s-tabfold]) | no reason to change: tabs for the views, folding inside one |

Measured in a browser window of 1280 × 900 with the same three containers, two of them with a card in trouble and one without:

| | Before | Now |
| --- | --- | --- |
| Where a view begins, from the top of the page | 463 dots | 373 dots |
| Height of the page with "Network" | 2,079 dots, 503 words in the desk | 1,489 dots, 403 words |
| The same on a telephone (390 dots wide) | 4,152 dots | 3,196 dots |
| Height of the page with the task manager | 1,320 dots | 1,229 dots |
| Buttons above its table | 11 | 6, and a menu with 4 |

What it costs: "Every process", "Only mine", "Compare from now" and "Hold still" need one click more. The menu says how many of the first two are on. Nobody but its owner has used this page, so the table says that there is less to look past, not that it is easier to use.

#### Two projects, one network: an audit

Compared on 28 December 2026: this project, [opencode-deepseek-jev][jev] at `5fe9541`, the source of [Reticulum][rns] 1.6.2, and how [Haven][haven] uses it.
opencode-deepseek-jev repairs links: it watches radios, starts [Nebula][nebula] again and builds a spare Wi-Fi link. It contains nothing of Reticulum. This project uses the links.

| Question | Reticulum | opencode-deepseek-jev | This project |
| --- | --- | --- | --- |
| What is a node? | a key; its place may change | an address, `10.100.0.x` | was an address, now the key of its ssh server |
| When does a link work? | after a proof from the other end | the gateway answers a ping | after a sign-in |
| How many ways are known? | one for each destination | mesh, second radio, spare link | was one, now all that the node reports, and through other nodes |
| When one fails | asks the network for another, at most once in 20 s | restarts, changes the radio; at most 4 actions in 15 minutes | takes the next that works, one search in 20 s |
| When one comes and goes | not compared | switches the second card's own connecting off | takes steady ways first, until it has calmed down |
| How is that noticed? | a link that is silent for twice its interval, 5 to 360 s | a timer looks at the cards | three pings lost, about 8 s |
| Without DHCP | link-local IPv6 | no, except on its spare link | link-local IPv6 |

Taken, as ideas and written anew: the first, second, fourth and sixth line from Reticulum's [Transport.py][rnstransport] and [manual][rnsmanual]; from Haven's list of changes, that a second
connection is *added* and never replaces the first, and that "connected" is only said once something has answered. Its code was not used: Reticulum's license adds conditions of its own, and Haven's is the AGPL.

Reticulum itself, with its remote shell `rnsh`, would also reach over radio and serial lines without any IP network. It needs a program that listens on each node, so it is not part of this.

Found in opencode-deepseek-jev by reading its source, not by a failure seen on the nodes, and not changed from here:

| Where | What | Consequence |
| --- | --- | --- |
| `peer-health.py`, `probe` | a node counts as well only if it answers a ping *and* port 21120 (RustDesk) | with RustDesk closed on all others, a healthy mesh is restarted, up to every 10 minutes. The ping alone should decide |
| `node-net-watchdog.py`, `quiesce_secondary` | it switches `connection.autoconnect` off for the profiles of the second radio, and nothing in that file switches it on again | the reserve may be missing after the next start |
| `ssh-harden.py` | it sets `X11Forwarding no` | no fault, but windows through `ssh -Y` end. This project no longer needs that |
| the same, `path_ok` | only the gateway is asked | "healthy" says nothing about the Internet or the mesh |
| its Nebula settings | no [relay][nebularelay] is set up in the repository | two nodes that cannot reach each other directly have no way through a third that both can reach |

#### Is gputaskman's logic any good here? An audit

Measured on 27 December 2026 with 1,067 processes, nearly all asleep, on two processors in the cloud, not on real nodes; [real nodes](#where-we-are) cost more, probably because their programs hold more files open; `scripts/xlab.sh node cost` prints yours. Time is that of one processor for one look, every 2 s.

| Its logic | Does it do its work here? | Cost | What became of it |
| --- | --- | --- | --- |
| Table of processes and system (`host.py`) | Yes, but it reads each process through a library | 46 to 48 ms | Never taken. Ours reads the same files itself |
| Graphics card for each process (`drm.py`) | Yes, where the driver tells. Cards before Intel's generation 8 do not | 25 to 29 ms | Taken. Here it goes with the table of processes: 37 ms together |
| It looks at every process each time | More than needed: who did not work holds the same files | | Changed: a sleeping process is looked at every fourth time. Together now 16 to 19 ms |
| A limit of 50 ms for each look | Yes. What was not reached comes next time | | Kept |
| Steady growth, not a jump; `diff`; the peak of `replay` | Yes | small | Kept |
| `record`: one line of text for each moment | Not for many nodes and days: every question reads all | | SQLite instead. "What used the processors in 7 days", 1.9 million records: 1.46 s before, 0.013 s now, from sums of each full hour, with the same result |
| Load of old Intel cards through [`perf_event_open`][s-perf] | Only with rights that a normal login lacks | | Not taken |
| Messages, other nodes, 3D, services | It has none | | Ours. 3D without a graphics driver took 82 % of a processor in the browser, now 6 % |

### Who may press the buttons

A page cannot start programs, so `scripts/control.py` does it, and only while you want it: `scripts/xlab.sh control stop`
ends it. It listens on 127.0.0.1 only. Every request needs a random key and must come from your local page; the page
trades a code that works once for that key. Commands never pass through a shell. Other sites are refused, this
project's public site too: when it shows your own copy inside itself, the browser keeps the two apart, and only your copy talks to
the helper. No other site can show it inside itself (`frame-ancestors` in `nginx.conf`; a fork names its own site there). `scripts/test_control.py` checks each of these. What was started is in `xlab/control.log`, in
the folder that `$XDG_RUNTIME_DIR` names.

The backend for the notes listens on 127.0.0.1 only as well, and answers only when it is asked as `127.0.0.1` or `localhost`. A site that points
its own name at your computer ([DNS rebinding][s-rebind]) gets "Invalid host header" and nothing else.

The desk follows ideas from the manual of [amiwm][amiwm], a window manager after the Amiga's: a stack of screens, windows
to front, back, hide and zoom, icons for what is hidden, a menu of tools with hotkeys, a box for a command. amiwm itself
cannot run these screens: it does not publish its list of windows in the [form that today's tools read][ewmh]. The desk contains no code from amiwm, whose
[license][amiwmlic] does not allow modified versions to be distributed without the author's consent.

## Troubleshooting

First look: `scripts/xlab.sh log` says what happened with your programs, and "What the buttons did" on the page does it for
the desk. The helper writes to `xlab/control.log`, and the last words of ssh about a node are in `xlab/node-NAME.err`,
`view-NAME.err` and `listen-NAME.err`, all in the folder that `$XDG_RUNTIME_DIR` names.

If the row you need is missing: [README.txt](README.txt) describes some cases at more length, and `docker compose logs` shows what the page's storage says.

### While installing

| What you see | Why | What to do |
| --- | --- | --- |
| "permission denied while trying to connect to the docker API" | your login may not use Docker yet | `sudo usermod -aG docker $USER`, then log out and in again. `groups` must list `docker` |
| "failed to connect to the docker API … check if the path is correct and if the daemon is running" | Docker does not run | `sudo systemctl enable --now docker`. If that fails, `journalctl -u docker` says why |
| "unknown shorthand flag: 'd' in -d" | Docker's Compose plugin is missing | `sudo dnf install docker-compose-plugin` from Docker's repository, or the package of your system |
| "failed to bind host port 127.0.0.1:8080/tcp: address already in use" (or "port is already allocated") | another program has the port of the page | `python3 scripts/page_port.py` chooses a free one, then `docker compose up -d` |
| the same with port 8000 | another program has the port of the storage | the same: `python3 scripts/page_port.py` names the container or service that has it and chooses another one. The page finds its storage at any port |
| "another copy is installed in …" | two copies on one computer would take the ports and containers from each other | update that copy, or stop it first as the message says |
| "PermissionError: … '/data'" in `docker compose logs` | SELinux, or a `data/` that belongs to somebody else | since 29 December the folder is marked for SELinux; `ls -ldZ data` shows whose it is |
| "failed to solve: … did not complete successfully" | a download failed while an image was built. The reason is some lines above | check the connection, then run the same command again: finished parts are kept. Behind a proxy, Docker needs [its settings][s-dockerproxy] |
| "your local page does not answer at …" | its containers do not run | `docker compose up -d`; then `docker compose ps -a` and `docker compose logs --tail 50` |
| step 5 of the page says "No card detected" | the page does not know your computer yet | `python3 scripts/host_probe.py` here, not in a container; then "Connect now" |
| the first program takes minutes to open | the 25.3.0 servers are being built, once | wait, or do it beforehand with `scripts/xlab.sh build`, which shows the progress |
| after an update the page looks as before | the image is the old one | `docker compose up -d --build` |
| an update stopped with FAIL | a check failed, or it ended well but printed an error that nothing caught. Before the commit, all files are put back | the reason is above the word FAIL; run the same command again after a network fault |

### While using it

**Your programs**

| What you see | Why | What to do |
| --- | --- | --- |
| a program fails in a 25.3.0 window | it can be the program, these windows or 25.3.0 | `scripts/xlab.sh compare PROGRAM` finds out |
| a program opens on the desktop instead, or without your settings | a copy of it is open there already. The window then gets a profile of its own, in `~/.local/share/xlab` | close the copy on the desktop first, then open it here |
| "Unlock Login Keyring" | the program keeps passwords in your keyring, and each window has a message bus of its own | your login password, or Cancel to go on without saved passwords |
| copied text does not arrive in the window | each window has a clipboard of its own | `scripts/xlab.sh copy-in`, and `copy-out` for the other way (needs `xclip`) |
| 3D and video are slow in the window | the processor draws them, not the graphics card | nothing yet; see [What comes next](#what-comes-next) |

**The control desk and the public site**

| What you see | Why | What to do |
| --- | --- | --- |
| Buttons copy commands instead of working | the helper is not running, or you are on the public site | `scripts/xlab.sh control`, or `scripts/xlab.sh control site` |
| the public site does not show your nodes | it is the same for everybody and cannot know them. Your own copy does | `scripts/xlab.sh control site`, or "Show my own copy here" |
| "Your own copy could not be reached from here" | it is not running, the browser or an ad blocker stopped it ([Local network access][s-lna]), or its port is another one | the page lists what to try; `docker compose port frontend 80` prints the port |
| "the page did not connect" | the message says how far your browser came: it did not open, it waits for your permission, or something stopped the page | choose Allow, and in Firefox also "Don't ask again for this site", or it asks at every visit ([Mozilla][s-ff-lna]). Then `scripts/xlab.sh control site` again. Without an answer for 45 s, your own copy of the page opens instead: it needs no permission |
| "The helper does not answer" | it is being updated or was ended | wait some seconds; or `scripts/xlab.sh control` |
| "This address was used before" | the address with the code works once, for 2 minutes | `scripts/xlab.sh control url` prints a new one |

**Other nodes**

| What you see | Why | What to do |
| --- | --- | --- |
| **no answer** at a node | it is off or asleep, or has no ssh server | on that node: `sudo dnf install openssh-server`, then `sudo systemctl enable --now sshd` |
| "Reached by another way" | its usual address does not answer, another one does | nothing: it goes back by itself. "Network" says what failed |
| "this computer is not in that network now" | the address belongs to a network that this computer has no card in | nothing, or join that network with a second card |
| "this login may not ping" | `net.ipv4.ping_group_range` leaves you out | nothing: ways are still tested, only less often. Fedora allows it to all |
| "First step that fails: …" at a network card | see the reason beside it | "Connect it again"; if it comes back, the lines of the journal below say what happens |
| "so there is no reserve" | only one way to it works | see why the others fail in "Network"; often a firewall there, or a second radio that is off |
| a card "is unstable" | it works now, but dropped out several times in the last hour | see "most often because" at the card. For USB cards try another port, without a hub, or another card; some small Realtek ones are [known][s-rtl] for dropping connections |
| "belongs to …, and … has no such card now" | a USB card has another name in another port | "Let this card use it" |
| "comes and goes, so it is avoided" | that way failed several times in a short time | nothing: it is used again when it has been steady for a while |
| "another computer answers there" | an address that the node had belongs to another computer now. Nothing was sent | nothing |
| "the desktop did not accept a window: cannot open this display" | until 28 December: the ssh server of that node did not pass windows on. Its settings may forbid it, or [SELinux][s-selinux] on newer Fedora releases | update this project: `git pull`, then `scripts/xlab.sh control` |
| "does not accept windows: …" | the X server of that node refused; its own words follow | `scripts/xlab.sh node check` shows which directions work |
| **sign-in needed** | it does not know your ssh key yet, or you do not know its key | press "Set up sign-in" |
| **key changed** | the node was installed again, or something else answers at its address. Nothing was sent ([ssh_config][s-ssh]) | only if you installed it again: `ssh-keygen -R ADDRESS`, then "Set up sign-in" |
| "nobody is logged in at that node's screen as you" | a desktop, its windows and its sound exist only after a login at its screen, by the same user | log in there, or open its programs here |
| "opened no window" with a node | a copy that is open there already took over | close that copy, or use it in the view "Desktop of …" |
| "no connection to the next node: …" | the node in between was reached, but the last one does not answer it | look at that one; the end of the message says why |
| "… gets no connection to that address: …" | the node in between answers, but that address does not answer *it*. In brackets: the network card that it used | "a router behind" means that it is not in that network itself; a firewall on the last node is another reason. "where no computer answers for that address": it is in that network, but the other node is not there now, or the router keeps its Wi-Fi clients apart |
| "… is not in that tunnel" | the address exists only inside a tunnel, and the node in between sent it to its router | nothing: it is not counted as a failure |
| "reaching it over the network" takes about 1, 3 or 7 s | the first packets were lost. A computer asks again after 1 s, then after 2 more, then 4 ([RFC 6298][s-rto]). It fits a tunnel that has to be set up first | nothing, if it happens once. If it happens each time, compare it with the other ways to that node |
| "It stopped at …" | the sign-in ended in that step | "waiting for its ssh server": the server is busy or the way is slow; "opening the session": see the next row |
| a sign-in takes seconds, most of them for "opening the session" | on that node, the login service or a start file of the shell takes long | there: `time bash -ic exit` shows what the start files cost; `journalctl -b -u systemd-logind` what the login service says |
| the same for "waiting for its ssh server" or "checking your key" | the node is busy, or its ssh server looks something up first | the task manager shows what keeps it busy |
| "would be reached through itself" | the nodes in between form a circle | leave out "through" for one of them |
| "maximum recursion depth exceeded", or all nodes stay at "connecting" | until 30 December: two nodes that had dropped out at once were each to be reached through the other | update this project: `git pull`, then `scripts/xlab.sh control`. It heals by itself |
| "it is there already, so nothing was copied" | copying never replaces anything | choose another folder, or move the old one away |

**Copy and paste with a node's desktop**

| What you see | Why | What to do |
| --- | --- | --- |
| copied there, but nothing arrives here | the page passes it on only while "Use mouse and keyboard" is on | turn it on, or press "Get what was copied there" |
| "Your browser did not let the page copy … by itself" | browsers allow it only for some seconds after a key or a click ([Clipboard API][s-clip]) | press "Copy them here" |
| pasting there gives an old text | your browser gave the page nothing: the clipboard holds a picture or a file | copy it as text; files go through "Copy files" |
| "is longer than 1,000,000 bytes" | more would hold up the picture | save it as a file and use "Copy files" |
| after "Close the view", pasting there gives nothing | on X, a copied text stays with the program that owns it ([ICCCM][s-icccm]), here with the view | paste before you close the view |

**A node's desktop and sound**

| What you see | Why | What to do |
| --- | --- | --- |
| "that desktop uses Wayland" | there, a program must ask the person at the screen before it may see it ([portal][s-portal]) | choose an X11 session at the login of that node |
| the disk of a node is always busy with `journalctl`, and programs stand still for it | a program on another node has that run there through ssh, again and again | `scripts/xlab.sh node why NAME` names that node, the program and its service. opencode-deepseek-jev did that until its change of 31 December 2026 ("bound the journal searches"). Is it up to date on the node that it runs on? |
| `cupsd` uses a processor all the time | it serves printers, and somebody asks it again and again | `node why NAME` says who is connected to it. On that node: `sudo systemctl restart cups`. If it comes back and you have no printers in the network: `sudo systemctl disable --now cups-browsed` ([a known case][s-cups]) |
| few pictures/s, "Held back by: that computer" | the processors there have no time: a film that Firefox unpacks with the processor uses most of them | `scripts/xlab.sh node why NAME` says what they are used for. Then [a film makes a node slow](#a-film-makes-a-node-slow) |
| the sound has holes, or none comes | from 31 December, 14:06 (UTC), to the next update that was a fault of this project | update this project. `scripts/xlab.sh node picture NAME` lists how many holes there were, and whether the sound came in single packets |
| the picture is slow or rough | the line below it ends with "Held back by": the way there, that computer, or this browser | press "Why is it slow?", or `scripts/xlab.sh node audit NAME`. It lists what it found, the worst first, and what the measurement before said. Then: a cable instead of Wi-Fi, a smaller video window, or fewer programs on the busy computer |
| many pictures/s, and it still stutters | until 30 December the node raised the rate of a film by a third in a second, so every 2 to 3 seconds the pictures stood in a queue. Later the same day: each lost packet held up all that came after it, see [below](#how-we-got-here). After that: hold-ups longer than 0.7 s, or the video itself stutters there | update this project. The line below the picture counts the stops, and says how many packets get lost. `scripts/xlab.sh node picture NAME` shows whether the way carried more on other days, and through which network card |
| "Single packets do not come through, so all goes through ssh" | something on the way lets no UDP through, or the node is reached through another one, or `libcrypto` (OpenSSL) is missing there. `scripts/xlab.sh node picture NAME` says which | it works all the same, only less evenly where packets get lost. A direct way to that node, see "Network" |
| the picture comes seconds late | until 30 December the sound was not packed: 1.5 Mbit/s, most of what a narrow way carries, and the picture waited behind it | update this project. "Sound off" shows whether it is that |
| "the sound comes without being packed" | `libopus` is missing on that node, or this browser cannot unpack Opus ([WebCodecs][s-codecs]) | on the node: `sudo dnf install opus`. Or "Sound off" on a slow way |
| "No module named" something, on every node; or "the helper behind these buttons still is the old one" | the files were updated, but the helper that runs still is the program from before | "Start it again" on the page, or `scripts/xlab.sh control renew`. Programs and windows stay open |
| "Its monitor is in standby", or everything there moves about once a second | while a monitor is in standby, the X server gives programs that wait for it a made-up one with 1 picture a second ([source][s-fake]), and keys pressed by a program do not end standby. Until 30 December "Use mouse and keyboard" did not switch it on | update this project. "Use mouse and keyboard" and "Switch it on" do it now, and it stays on while you work there |
| it takes long until the picture appears | the line below it says which step took how long: signing in, starting there, the first picture. "Starting there" is long when that computer waits for its disk or a processor | "What holds it up?" in the task manager, or `scripts/xlab.sh node why NAME` |
| what moves is soft, "half the size" | the way is too narrow for a whole film, below about 0.4 Mbit/s for a video at 1280x720, or 1.1 where the node is too slow for VP9 with the whole size; what stands still becomes exact again. The browser here makes it sharper if it has WebGL 2, and says so below the picture: in Firefox, `about:support` shows WebGL 2 under Graphics. On 30 December, from 17:27 to 21:00 (UTC), it began already below 6 | a cable, a better Wi-Fi card, a smaller video window |
| it was good, and stays poor after a short disturbance | until 30 December: the node took a way that only became longer for a full one, sent less and less, and never found out | update this project: `git pull`, then `scripts/xlab.sh control` |
| "Why is it slow?" says that the journal is flooded | one program writes many lines a second there, and each goes to the disk. It is named | look at what it says: `scripts/xlab.sh node messages NAME` |
| on a slow connection, video stays below about 13 pictures/s and uses all of it | the node has no `libvpx` (Fedora's Firefox brings it), or this browser cannot play VP8, so there are single pictures only | on the node: `sudo dnf install libvpx`. `libyuv` makes it quicker still |
| about 10 to 20 pictures/s and very many Mbit/s | that node has no `libjpeg.so.62`, so each picture is a PNG | Fedora: `sudo dnf install libjpeg-turbo` |
| the picture is rough and never becomes exact | something moves all the time, or the connection is full | stop the video, wait some seconds |
| "no sound server of yours answers there" | PipeWire or PulseAudio does not run for you on that node | log in at its screen; check there: `systemctl --user status pipewire-pulse` |
| the sound is connected but silent | nothing plays, or another output became the default after you connected | "Stop its sound", then "Hear its sound" |
| no sound in the browser at all | browsers may keep a page silent until you click on it ([Web Audio][s-audio]) | click a button of the page; look at the volume of the tab |
| mouse and keyboard need `libXtst` | the library that presses the keys is missing there | `sudo dnf install libXtst` on that node |

#### A film makes a node slow

"What holds it up?" in the task manager, or `scripts/xlab.sh node why NAME`, shows what a busy program uses the processors for: "firefox used it for: unpacking video 96 %". If a node has no time left for its
own film, nothing can make the view of it smooth: it shows at most what happens on that screen. The line below the picture says both: how often the screen there changes, and how many pictures are made of that. What helps, the easiest first:

1. **A smaller film.** 1080p has 2.25 times as many dots as 720p, and 720p has 2.25 times as many as 480p.
2. **Let the graphics card unpack it.** `scripts/xlab.sh node film NAME` asks the card and its driver what they can, and says what is missing, with the command for it. In Firefox on that node, open `about:support`: the row HARDWARE_VIDEO_DECODING says whether it may ([Fedora's page][s-ffhard]). `vainfo` (package `libva-utils`) lists the kinds of films that the card can unpack.
3. **For H.264 on AMD**, Fedora leaves that part out of its driver. With [RPM Fusion][s-fusion]: `sudo dnf install mesa-va-drivers-freeworld libavcodec-freeworld`, then start Firefox again.
4. **An older card may know H.264 only**, while web sites send VP9 or AV1. `scripts/xlab.sh node film NAME h264` makes Firefox ask for films that the card can unpack, from its next start on; `off` takes that back. The extension enhanced-h264ify is for the same, but it often comes too late: see [2 January](#how-we-got-here).

A card without its own driver (`simple-framebuffer`, as on ws24) can do none of this. `scripts/xlab.sh node audit NAME` says why there is no driver.

**Task manager, history and messages**

| What you see | Why | What to do |
| --- | --- | --- |
| the task manager shows `?` for the graphics card | the driver does not say it for each process, or the process is not yours | nothing is wrong; the line of the node shows the whole card where the driver tells it |
| the history shows gaps | nothing was recorded then: the page was closed, or the node could not be reached | "Record all the time" |
| "You are currently not seeing messages from other users and the system" | your login there may not read the whole journal | on that node: `sudo usermod -aG systemd-journal $USER`, then log in again |
| "requires interactive authentication" | that service belongs to the system | copy the command from "What is it?" into a terminal on that node |
| a service comes back after it was stopped | something else starts it: a timer, `Restart=`, or an option of the start such as `console=ttyS0` for `serial-getty@ttyS0` | "Switch off". Where nothing is enabled that could be switched off, the command is [`mask`][s-sctl], which keeps everything from starting it |
| the 3D view moves in steps | the processors draw it, because the browser has no driver for the graphics card, or drawing was slow | nothing is wrong; it then draws one picture every 2 s, and at once when you turn it |
| "its journal is slow to read" | the journal is large or the computer busy | the app goes on reading; to make it smaller, on that node: `sudo journalctl --vacuum-time=30d` deletes messages older than 30 days |
| a program of root, or of a user, without a name | its connections belong to somebody else, so which process has them is not shown to you | on that node: `sudo ss -tnp` |
| "This browser shows no 3D here" | WebGL is off or not available | the table and the history show the same |
| "has no driver: the processors draw" | that node's graphics card runs without its own driver | the line below it names the card, and options of the start like `nomodeset` that forbid the driver. On that node, `lspci -k` shows which drivers there are for it |
| "may only get out of the way" | Linux lets everybody lower a priority, but not raise it again | start the program again, or as administrator: `sudo renice 0 PID` |
| "no limit is possible here" | the systemd that runs as you did not take the order, or the kernel does not count processors for your programs. The message says which | "Let others go first" and "Pause" work without it |
| "Not proven: the load changed by itself meanwhile" | something else began or ended in those 12 s | press it again, best twice |
| a program in a terminal stands still after "Prove it" or "Pause", and the shell shows its prompt | until 30 December it was stopped with a signal. The shell notices that and takes the terminal back, and the program stops again when it wants to read a key ([Bash][s-jobs]) | type `fg` in that terminal. Then update this project |
| "runs in a terminal. A pause with a signal would take that terminal away from it" | the systemd that runs as you cannot be asked there, so there is no way without a signal | "Let others go first" works |
| "runs in a terminal, and would come back without one" | its input and output are that terminal | end it, and start it again in that terminal |
| "What others do is hidden from you" | the kernel shows what a program reads and writes only to its owner | on that node: `sudo iotop -oPa` |

## How we got here

In short: it began as a page that *explains* XLibre 25.3.0, and each step came from a question that the last one left open.

1. **Explain** (25 December). A page with models of the four new features. It could not say whether *your* programs work.
2. **Try** (26 December). `xlab.sh` runs your own programs on the real 25.3.0 servers, in windows. Then: does it work, and if not, whose fault is it?
3. **Test and compare** (26 and 27 December). Tests that look at pictures and saved files, and a control on your own X server.
4. **Control** (27 December). Buttons instead of commands, first for this computer, then for programs, windows, desktops and sound of every node.
5. **Watch and understand** (27 and 28 December). What runs on all nodes, what it says word for word, who talks to whom, and what fails again and again.

Step by step, with what each one taught:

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
| 27 Dec, 21:30 (UTC) | More pictures, and sound | One picture at a time also kept a *fast* connection waiting. Now up to five are on their way, small ones (JPEG) while something moves, exact ones (PNG) when it stands still. The X server says what changed, so nothing is compared while nothing moves |
| 27 Dec, 22:00 (UTC) | Your own copy inside the public site | "Why does the site not show my nodes?" The rule that a website may not command your computer was right, but nothing on the site led to the page that may |
| 27 Dec, 23:00 (UTC) | A film for slow connections | A real node gave 10 pictures/s where the test computers gave 50. A connection of that speed gave the same numbers here, so it looked like the cause. The node now compares both costs and takes the quicker way, and `node speed` measures the cause |
| 27 Dec, 23:08 (UTC) | Shared memory; open pages survive an update | The measurement disagreed with the guess: reading the screen was slowest. And each update gave the helper a new key, while a tab that was still open deleted the key of the new one. Now the key stays, and "its buttons work" is said only after a page has connected |
| 27 Dec, 23:39 (UTC) | A test that failed on one computer only | It read files in the order in which the disk names them, and that order differs. The check stopped the update before anything was published. Now the test tries both orders |
| 27 Dec, 23:57 (UTC) | Task manager for all nodes | "Which computer is busy, and with what?" needed one terminal for each. A browser opens only a few connections to one address, so the helper joins all nodes into one stream, and each sends only what changed |
| 28 Dec, after 00:00 (UTC) | History, messages and pictures | The table said that `systemd` was busy on ws24, but not why. The reason is in the messages, so they are now beside the numbers, on one time line. The first version gave an error to every program of the same name; now it belongs to the one process that said it |
| 28 Dec, after 01:00 (UTC) | Connections between nodes; whole texts | The first real use showed four faults: texts over 4096 bytes, every report of a crash, came without their words; one node read its journal for more than 40 s; "most often" named the sender but not the message; and nothing told why ws24 has no graphics driver. The first and the last have a test now |
| 28 Dec, after 02:00 (UTC) | An audit, and what comes again and again | The log of the real nodes showed faults of ours: errors of the X server from 18 December stood under "last 24 hours", and "Error: stepping, database is locked", 175 times in 2 minutes, was missing because its program calls it information. It also showed that most messages came from a few services that start and fail all day. Those are now the first thing you see, with the buttons beside them |
| 28 Dec, after 03:00 (UTC) | A test that missed its target | The audit did not ship at first. A new step of the browser test scrolled the page, and the time line it drags over next then lay outside the window, on a computer with slightly taller letters. Nothing was published. The test now brings its target into view first, and was tried with five window heights and letter sizes |
| 28 Dec, 15:00 (UTC) | The first costs from real nodes; this README | The audit had measured 1,067 sleeping test processes. The real nodes have about 160, and a look costs two to three times as much there. A test showed what counts: the files that *busy* programs hold open, not the number of processes. And a new installation, with each usual fault caused on purpose, showed three faults: the manual quoted an old message for a taken port, it did not mention port 8000, and the control desk did not follow the page to another port. All three are mended |
| 28 Dec, after 16:00 (UTC) | Several ways to each node | The nodes repair their own mesh, but the desk knew only the mesh. Its first version had a fault that no unit test showed: the way through another node and the direct one shared one connection, so the desk believed itself back on the direct way and was not. Cutting the real connection between two containers showed it: nothing happened |
| 28 Dec, after 17:00 (UTC) | The network in one picture | The first real test said "6 of 10 ways work" for ws24 and "6 of 11" for Darkhouse. Most of the others were no fault of the nodes: lighthouse was not in those networks. A count that mixes the two misleads, so they are apart now. And knowing that a way fails is not knowing why; the cards, step by step, say it |
| 28 Dec, after 18:00 (UTC) | One view at a time; cards that keep dropping out | The log of the real nodes said that the USB card of ws24 "works". Below it stood that its router had given it no address 203 times in the last hour. Looking only at this moment is not enough, so the last hour counts now. A picture from the real page showed the block about ways three times, and a page so long that nothing stood out |
| 28 Dec, after 19:00 (UTC) | Windows between nodes again | The first pictures of the new page showed "cannot open this display" four times in a row: no window could open on another node any more. It had worked the day before, and nothing here had changed it. The way through the ssh server's own forwarding depends on settings and SELinux rules of each node, and the message did not say so. Now the windows travel inside an ordinary command, and `node check` tries every direction |
| 28 Dec, after 20:00 (UTC) | Copy and paste with a node's desktop; Detour's ideas tested | Copying from the shown desktop did not fail, it had never been built: only typing your own text there was. The test in a terminal then showed two more faults: Shift was let go too early, so Ctrl+Shift+C interrupted the program there; and Ctrl went up before a slow paste, which left a plain "v". The way through another node had the same cause as the windows: it needed the forwarding of the ssh server. And the version before this one broke `node list` and the last step of "Set up sign-in": a new function had the name of an old one. A test looks for that in every script now |
| 28 Dec, after 21:00 (UTC) | Why a way fails, and why a sign-in is slow | Three ways through another node still failed on the real nodes, with the words "no answer through Darkhouse" and no reason. Forbidden forwarding was not their cause, as assumed before. The reason was lost here: ssh gave up after 4 s, before the node in between could say it. The same log showed sign-ins to ws24 of 4.6 to 7.1 s over five networks, and 1.2 to 1.9 s to Darkhouse, without saying where the time goes |
| 28 Dec, after 21:47 (UTC) | A slow time that had passed | 46 minutes later the same five ways to ws24 took 1.0 to 1.5 s. So its cause was a passing one, and is not known: ws24 or lighthouse, which had just run all tests, may have been busy. A test by hand comes too late for that, so slow times are written down when they happen. The first real use also showed a wrong label: the sign-in to Darkhouse on the way was called "waiting for its ssh server" of ws24 |
| 28 Dec, after 22:45 (UTC) | Less to look past | Copy and paste with a node's desktop works in real use. The page was still long: each node in trouble also showed all that was well, and the same explanation stood below each of them. What tests with people say was looked up first, see [What is folded away, and why](#what-is-folded-away-and-why). The same log showed one sign-in to Darkhouse through the mesh of 3.9 s, 3.1 s of it for reaching it, while its Wi-Fi took 0.9 s |
| 29 Dec, after 00:20 (UTC) | An audit of the whole repository | A closed node in "Network" opened again by itself after "Show it"; a mistake of the version before. The backend answered under any name, unlike the control desk. One of its packages, starlette 0.41.3, had 7 known weak points; by their descriptions none touched what is used here. There was no license. All four are fixed. Their tests found one more: a click on the node that was chosen already emptied its list of programs until another node was chosen. What it also found is in [What comes next](#what-comes-next) |
| 29 Dec, after 01:20 (UTC) | Full screen that fills the screen | Its owner saw that it did not, and that it jumped at times. The title, buttons and messages took their height from the picture, and each time one of them came or went, the picture changed its size: in a test between 1059 × 662 and 1118 × 699 dots of 1280 × 800, and in the page it moved by 37 dots. Now they lie on top of it, and in the page their line is always there |
| 29 Dec, after 14:30 (UTC) | One command to install it | "Can it be used with a one-shot curl or git clone?" It took ten commands, and what was missing showed up one at a time, late. "Put this desk there" had half of an installer already, with faults of its own: the port it chose was forgotten by the next `docker compose up`. Now both are one script. Its tests found a fault before anyone else did: saving the port could join two lines of `.env` |
| 29 Dec, after 15:25 (UTC) | The installer on a real computer; programs by kind | It worked on lighthouse the first time, but took 98 s to find out that there was nothing to build, and 34 s of that were spent before the first step. Waiting for Docker Hub was the first guess. A test with Docker Hub cut off spoke against it: an image that is fixed by its number needs no answer from there, and it had taken as long as the others. So the disk is suspected, and a slow build now measures both. The same test showed that nothing could be started again without the Internet. The long list of programs has kinds now |
| 29 Dec, after 16:00 (UTC) | What a slow step waits for | The next run took 48 s to look up the pinned image and 7 s for the two others. Was the disk to blame, or does Docker forget such a lookup and ask again? Its source names a limit of 5 minutes, so a fix was written: keep these images. Then Docker's own store was watched for 7 minutes and through a cleanup: the lookup stays as long as the build cache does, so that fix would have changed nothing, and was thrown away. Now every step that takes more than 20 s says how much of its time was spent waiting for the disk, for memory or for a processor, and a slow lookup is repeated once |
| 29 Dec, after 17:35 (UTC) | Port 8000 no longer matters | The look at the nodes said that Darkhouse cannot have the desk: port 8000 was taken, and "a program of another user" was all it could say about it. It names the container or service now, without administrator's rights. The better question was why this port at all: only because the page asked for its storage there. Now the page asks at its own address and its web server passes it on. And why Docker is slow on lighthouse is settled as far as it can be: Docker Hub answered in 31 ms, while a step that reads 2 bytes from the own disk took up to 3.3 s |
| 29 Dec, after 18:07 (UTC) | An error that no gate saw | Every gate had passed, but in the middle of the output stood an error of the control desk's helper. It had stood in two evidence files before. A step counted as passed if it ended with 0, and Python ends with 0 when only a side thread breaks. Behind it were three faults. The test of the helper left one setting in place, so on lighthouse it signed in to the real nodes. The helper waited for such sign-ins before it ended, 4 to 6 s in a test. And it kept its port for that long, so after an update the next one got another port and key, and open pages lost it: in a test, 3 times of 3. Now it ends at once, the test knows no real node, and a step that prints an error that nothing caught does not pass |
| 29 Dec, after 20:21 (UTC) | The reasons behind two short messages | dnfdragora was the only one of 42 programs that did not open, and four earlier runs could only say "an error". Asked directly, the message bus answered in a second: its package service is masked on lighthouse, which means that an administrator switched it off. So the blame moved from the program to the computer, and `xlab.sh` prints the command that switches it on again, but never does that itself. The other message was "the page has not connected yet". 4 of 16 runs ended with it. An updated helper was the first suspect, but the logs cleared it. Nothing had been written down that could tell more, so now the log of the page's own web server says how far the browser came. The first try of this update stopped at its own test and put all files back. The program had found the masked service, and that it is off since 26 April. The test had expected no date, because it looked at the real computer, and where it was written that service is not masked |
| 30 Dec, after 08:17 (local) | A poor picture that stayed poor | Its owner saw that the live picture had become worse, and asked for an audit of computers and connections. A made-up link that changes showed first that the program itself was one cause: when the way only became longer (5 to 90 ms), the node took the longer trip for a jam, sent less, and took the little that it sent for all that the way can carry. In 8 s it fell from 19 to 0.5 Mbit/s and stayed there. Now it lets the way run empty now and then and measures it anew. Looking for the reason of the last stutters found another fault: every 2 s a notice of the X server could be read and forgotten, and then a film stood still. What else slows the real nodes down is not known yet; `node audit` measures it |
| 30 Dec, after 15:19 (UTC) | Each through the other | `node audit` did not get to measure the nodes: it ended in "maximum recursion depth exceeded", and so did every other command for them: ws24 was to be reached through Darkhouse, and Darkhouse through ws24. How that came about was not seen, but a test makes the same state: both nodes drop out at once, two searches run side by side, and each still sees the other node as reached directly. The fault is as old as the ways through other nodes, and nothing could end that state. Now a choice is checked once more at the moment it is saved, a circle that is on the disk already is not followed and goes away by itself, and the direct way is asked once more before a detour is taken. The part that asks a node again and again also survives a fault of its own now |
| 30 Dec, after 15:46 (UTC) | A monitor in standby, and who holds a computer up | The audit ran through on the real nodes. ws24 had too much to compute: programs waited for a processor 89 % of the time, OpenCode and Firefox used most. On Darkhouse the disk was busy 99 % of the time, and programs waited for it 66 %; by whom was not known, since the audit did not ask. All six direct ways carried only 1.7 to 3.7 Mbit/s, all through one USB Wi-Fi card of lighthouse that agrees on 48 to 54 Mbit/s. An earlier estimate here, about half of 54, was far too hopeful. And its owner found Darkhouse in standby: "Use mouse and keyboard" had never switched a monitor on, an omission of this project. Now it does, a view opens in a third of the time on such a way, a film comes with half the size when a whole one does not fit, and the task manager says who holds a computer up, proves it, and measures again after each step. On the way came three more faults: two questions to one node at once shared a file, a page that was still open from the version before stopped at a new line of the helper, and ending a program could leave some of its processes, so that a restart doubled the load |
| 30 Dec, after 17:25 (UTC) | One test that failed, and what hung on it | The update before did not get onto the live site: on GitHub a new test failed, "started again, and not twice". There everything runs inside a service, and "Restart" took each program in a service for the service itself. On a desktop that could have restarted all that a service holds, so the test was right, and no computer here had shown it. The failed step then left out the last one, which starts the control desk's helper again. So the old helper went on with new files under it, and both nodes answered `No module named 'stalls'`. Now a helper keeps what it was started with, notices an update, and is renewed whatever happened before. Running that test again and again found one more: a program that ended very quickly counted as "has ended already", in 4 of 25 tries, and its other processes stayed. Its owner also saw that video came late. A picture with a clock in it showed why: the sound was sent without being packed, 1.5 of the 1.7 to 3.7 Mbit/s that those ways carry |
| 30 Dec, after 18:27 (UTC) | A proof that did harm | The update passed on GitHub too, which confirms the reason of the failure before. Reading how the experiment would treat OpenCode on ws24 raised a doubt, and a test in a real terminal confirmed it: "Prove it" and "Pause" stopped a program with a signal, its shell noticed, took the terminal back, and the program stopped for good at the next key. "Pause" had done that since 27 December. Now the kernel holds such a program without a signal. The same log showed what the answer still lacked: no process numbers to go on with, a `python3` with 34 % on Darkhouse that nobody could place (programs of this desk go by their own names now), and no word on what Firefox read there. That disk is a hard disk, and it was busy 94 % of the time with 198 small pieces a second, about the most that one can do |
| 30 Dec, after 19:24 (UTC) | Many pictures, and a stop every two seconds | Two things. First, the update did not install, and rightly put everything back: three checks failed on lighthouse that had passed here and in containers. They stopped a program with a signal, and there they ran in a terminal, where such a program is now held without one. So the tests were wrong; that the hold without a signal works on a real node is what they showed. Second, its owner saw that the desktop of Darkhouse stutters and is less sharp than days before, and was right on both. Old and new versions side by side, on a way of 2 Mbit/s: since the morning a film rose by a third in a second until the pictures stood in a queue, so it stopped 9 times in 24 s, with 25 pictures/s on average. No line said that, since only the average was shown. And since the afternoon each film below 6 Mbit/s began with half the size. Now it follows the rule of WebRTC, comes as VP9, packs a new scene roughly at first, and the page evens out short hold-ups; stops are counted and recorded. Not all of it is the program: the way to Darkhouse carried 10.3 and 8.8 Mbit/s on 27 December, and 1.8 to 2.1 on the 30th. The guess that lighthouse had changed to another Wi-Fi card in between was wrong: `node picture` showed that its built-in card was connected on all of these days. And the made-up ways of this test were far better than the real one, see the next row |
| 30 Dec, after 22:43 (UTC) | Tested on a way that was too good | "Still stutters. Fix or revert", and its owner was right again. The new `node picture` gave the real numbers for the first time: 0.8 to 6.4 pictures/s from Darkhouse, over a way that took 0.3 to 0.7 Mbit/s. All tests here had used at least 1.8 Mbit/s without a lost packet, and with BBR, another rule for sending than the one that Fedora has. In reality 7 of 100 packets had to be sent again. TCP takes that for a jam and sends less, and everything behind a lost packet waits for it. So a made-up link was built that loses, delays and queues whole packets, and a node that is slowed down to the speed of Darkhouse. There the version before made 0.3 to 4.8 pictures/s, and those of 27 December 0.5 to 0.7: going back would have made it worse. Four ssh connections side by side did not help. Single packets do, as in every video call: 25 pictures/s on the same link. Two more causes on the way: large single pictures went out before the node knew what the page can play, and a longer queue allowed an even longer one. The searches of this desk in the journal now wait until nobody else needs the disk; two such searches had kept that of Darkhouse busy for 99 % of the time, whose they were was not recorded. `node why` names that now |

| 31 Dec, after 14:17 (UTC) | A sound that this project broke, and a processor without time | "Darkhouse still stutters, frame rate poor, image quality ok, sound very intermittent." Two faults were made here the day before. The sound stopped after a second, because the page's answer "this has arrived" ran into an error on its way to the node. And what evens out the pictures switched itself on at 10 pictures in a second, and off below: Darkhouse makes about 10, so it went to and fro, and tore holes into the sound. All tests had passed, because every one of them had the sound switched off. The measurements from the real nodes also show that single packets did their work: nothing got lost any more, and the way was free. What held the picture back now was the processor of Darkhouse: programs waited for it in 80 % of the time, Firefox alone used 174 % of one. The page blamed the way, which was wrong. So a picture there now needs about half the work: where the film has half the size anyway, the X server makes it small before it is read. The page says what a program uses the processor for, and whether the graphics card helps. The sound has single packets of its own |
| 31 Dec, after 19:32 (UTC) | A search that nobody waits for any more, and a comparison that proved nothing | The log of the update above. Darkhouse made 23.4 of 30 pictures/s with a made-up video, 11.2 the time before, and did not stop once. But its processors had time now, so not all of that is the merit of the update. Its disk was busy 99 % of the time with two searches in the journal, and Firefox stood still for that. "Started by bash" was all that the desk said. They came through ssh: `observability-extras.py` of the user's own [opencode-deepseek-jev][jev] asks for them every 30 s and waits 12 s. On a hard disk they take longer, go on when nobody waits any more, and the next ones come on top. So the desk now says from which node a program was started, and by which program there. ws24 made 6.5 pictures/s in packets and 10.5 through ssh. Both were measured once, one after the other, on a computer that was short of everything, so that proves nothing. But on a crowded test node packets were slower as well, 21.4 against 24.5, and that had been seen before the update and taken for a fault of the test. The thread that sends them asks for a processor half as often now, and there both are equal. `node try` measures twice, in turn, and says what the programs there waited for |
| 31 Dec, after 22:17 (UTC) | A search without an end, and whose fault a stop is | The log of the update above. `node try`, twice in turn: Darkhouse 15.4 and 16.0 pictures/s in packets, 14.3 and 11.6 through ssh; ws24 11.4 and 16.7, and 12.1 and 12.3. So packets are not slower there. Darkhouse made fewer than the day's best of 23.4, because Firefox used 178 % of a processor, 66 % of that for unpacking a video, and `cupsd`, which serves printers, 28 %. The two searches from ws24 were there again, one for 67 s. Why so long? `journalctl -n 40 --since -2h` goes back until it has 40 lines, however old, and looks at the date only then. With 600000 made-up lines and no match that took 240373 looks, and 776 with the date alone. This project had the same mistake in four places. Both are changed. On the real page the picture had stood still 50 times in 79 s of film, and nobody could say whose fault that was, so each picture now says for how long nothing had changed there |
| 1 Jan 2027, after 01:35 (UTC) | Just under a limit | The log of the update above. The change in opencode-deepseek-jev is in place: its pass over all nodes took 3.7 s instead of 10.9, and nothing waited for the disk of Darkhouse. `node film` named why Firefox is busy there: the card can unpack H.264, its driver leaves that out, and the card cannot unpack VP9 and AV1, which web sites send first. On lighthouse the same question failed, because libva writes lines of its own. And packets were slower than ssh again, 18.6 and 18.5 against 25.3 and 21.9 pictures/s on ws24. It was not the packets: with them the film had its whole size and took 29 ms for each picture, through ssh it had half the size and took 11 to 13. Half the size came only above 36 ms. Now it does above 26 |
| 1 Jan 2027, after 06:58 (UTC) | A test that needed luck, and stops with a reason | The update above was not published: one browser test waited for a line that needs 3 pictures within one second, and on a busy hard disk they came apart. It sends them at once now. The same log had the first real views with reasons. In 107 s of film on Darkhouse the picture stood still 4 times, 313 ms at most, each time because nothing changed on that screen either. In the 417 s before that it was 199 times: 52 times nothing changed there, 35 times Darkhouse made no picture, and 112 times the pictures came late. Late on the way, or because the browser on lighthouse had no time? Nobody could say, so now the page measures that as well |
| 1 Jan 2027, after 12:54 (UTC) | Warbling sound, a fuzzy film, and a coin in a test | The update was not published again: two names that came up equally often stood in another order, as Python orders them by chance. They go by name now, and all tests ran with 12 such orders while other programs kept the processors busy. Then you wrote that the sound warbles and the film is fuzzier, with more pictures. Both were right. The sound played pieces of 20 ms by 3 % quicker or slower to stay with the picture, which is half a semitone. Recorded from a browser, a tone of 440 Hz was wrong by more than 1 % for 34 and 39 % of the time. Now whole waves are left out or repeated, and it is 0.0 to 0.2 %. The film has half the size, or there would be fewer pictures, and a canvas makes that large in the simplest way. Now the graphics card here does it with 16 dots for each one |
| 1 Jan 2027, after 13:54 (UTC) | A view that nobody could ask about | The update above is published, and every check passed on lighthouse. But whether the sound and the film became better, the log could not say: `node picture` listed only views that were over, and the one of Darkhouse was still open. And `node try` measured beside it, which took a third of a processor of Darkhouse from the film that its owner watched. Now a view that is open is listed as well, with how many of its pictures were made sharper, and nothing is measured where somebody looks. ws24 had sent 19 to 28 of 100 packets twice, on a way of 3 to 5 ms. A packet was taken for lost as soon as three later ones had come. In a test in which 30 of 100 come 30 ms late, that sent 290 of 1490 twice; now it notices that they come after all, waits a little longer, and sends 5 twice. Whether that is what happens on ws24, its next numbers will tell |
| 1 Jan 2027, after 14:29 (UTC) | Two answers that were wrong | The first log with an open view. The film was made sharper for less than 1 of 100 pictures: a guard against slow graphics cards also counted the first picture, for which the card gets its program, and switched it off at once. It was said to work, and had only been tested without that guard. The first 10 pictures do not count any more, and when it is off, the log says why. And ws24 sends no packet twice because it was late: 27 and 7 of 100 are really lost on that way, so the guess above was wrong there. The film of Darkhouse stood still 53 times in 60 s, and 39 of those because nothing changed on its own screen. More pictures from here cannot help that, only less work for its processors |
| 1 Jan 2027, after 16:41 (UTC) | Four reasons, one behind the other | Why does the graphics card of Darkhouse not unpack films, and why is that computer so busy? First `cupsd`, which used 68 % of a processor; it was restarted without `cups-browsed`, and it is 0.3 %. Then the driver, which left out H.264; the package for that was installed. Still 0.0 %. Then Firefox, which had run since 29 December and knew nothing of the driver; it was started again. Still 0.0 %, and 130 % of a processor. A test was needed that does not guess: a second Firefox with a small film in H.264, made for the test. There the card worked 32 % of the time. So everything was fine, and YouTube had sent VP9. The best view of that day, at 18:41: 23.2 pictures/s in 2078 s, with one stop in 17 s, where the night before had one in 1 to 3 s |
| 2 Jan 2027, after 11:56 (UTC) | An extension that comes too late | The extension enhanced-h264ify was there and on, and still VP9 came: it loads its own script only when the page has begun. In a test the page asked first in 3 of 3 times. Later the card did unpack a film of YouTube, 27.6 % of the time, and Firefox used 48 % of a processor instead of 130: another moment, and perhaps another film. Firefox has a setting that is there from the start, and a second Firefox on Darkhouse took it. `node film NAME h264` sets it now. Six statements from here were wrong on the way: that a package was missing (it was there), that 10 Firefox ran (they were the helpers of one), that loaded libraries show that the card is used (they prove nothing), that a check should be run again when the computer is less busy (it had never asked the driver), that the searches in the journal were harmless now (two different ones ran at once and kept the disk busy for 86 s), and that sharpening a film takes 13 ms on lighthouse (the measurement could not say more than that). The last two are mended with this update, as is a script that ended with an error because Firefox had ended before it. It had not crashed: its owner had closed it and opened it again at 11:52:46, while the script waited for an answer, because the script said that this "has to be" done. A text that announces something must not read like a request |
| 2 Jan 2027, after 12:17 (UTC) | The best view so far, and a test that needed a quick disk | The desktop of Darkhouse came with 25.3 pictures/s for 207 s and stood still twice, 241 ms at most. In the 6 s that were looked at afterwards, programs there waited for a processor in 7 % of the time; on 31 December it was 80 %. Whether the card unpacked the film in that view was not measured. The update above was not published: one test started a small program and took the longest step for the one that it had made slow on purpose, 0.3 s. On the busy hard disk of lighthouse the start alone took longer. Now only the slow step is judged. The searches in the journal wait for each other on all nodes since 12:19 |
| 2 Jan 2027, after 12:52 (UTC) | Letters that were blurry for minutes | Published, and confirmed on Darkhouse: Firefox gets avc1, the card unpacks the film 32 % of the time, Firefox uses 54 % of a processor instead of 130, and "sound is good". But small letters on the film were blurry for a long time, then clear, then blurry again. That was the size of the film: where the whole one took a little too long to pack, it had half the size for 1 minute, then for 2, 4, up to 16, with a short try of the whole one in between. In half the size, letters of 12 dots cannot be read well, however much they are sharpened. To keep the whole size for longer was tried first, and made more stops. Now there is a size in between, three quarters, where only the processor is too slow. In a test with such letters on a film it came 4 dB nearer to the original than half the size, with the same number of pictures and stops. And the log says how long each size takes, so that the next decision needs no guess |
| 2 Jan 2027, after 14:22 (UTC) | Two reasons why it still was not sharp | Published as `c789649`. In the first view of Darkhouse with it, one picture took 32 ms with the whole size, 25 with three quarters, 20 with half. But half the size was still there for 48 % of 35 s. First it was blamed on the way, and the change for that did nothing in a test, so it was thrown away. Then the test showed the cause: after half a second above 34 ms, three quarters was off for as long as the whole size, 1 to 16 minutes. Now two seconds count, and it comes back after 15 s, later each time up to 2 minutes. The other reason is this browser: to make a picture sharper takes 60 to 96 ms on lighthouse, and not 13, so each view began sharper, stuttered, and became soft again. Far too slow is noticed after 15 pictures now instead of 40, and remembered for a day. And the log says which part of it takes the time, for a quicker way. dnfdragora was removed there by its owner because of error messages about its package service. They did not come from it: the tests of this project invent such failures, and showed them on the real desktop, four with each update |
| 2 Jan 2027, after 15:50 (UTC) | A test that failed by chance, and was right | The update against those messages did not get through: on lighthouse one test of the single packets waited 20 s for a message that never came. It looked like a busy moment. With 8 other programs at work it came again, in 2 of 14 rounds, and there were two faults. With more than 100 messages on their way, the oldest was thrown away, although the other end waited for it. And when everything on its way got lost at once, the question what had arrived had to wait for room that only an answer could make, so the picture could stand still for good. Now nothing is thrown away before it is there, and [such a question is never held back][rfc9002-probe]. After that: 0 of 150 rounds. On three kinds of ways, 8 pairs in turn, it is as fast as before. Whether a stop on a real node ever came from this, no log can say |

Ten rules came out of the mistakes on the way:

1. **Judge a program by its window**, not by its process. `code` ends at once and still works.
2. **A window is not success either.** It can be a password box, a start-up picture, or empty.
3. **Show the reason, not the last lines.** The useful line is often not the last one.
4. **Close programs the way a person does**, so that they can save and undo what they changed.
5. **Test with things made for the test.** Never with your files, settings or profile. Two tests broke this rule; see 29 December, after 18:07 and after 20:21.
6. **An exit code of 0 is no proof.** Read what the program printed as well.
7. **Test it the way it will run.** GitHub runs everything inside a service, you run it in a terminal, and no computer here did either. And an update has to work when only half of it arrives.
8. **Test it where it will run.** A test on a good network says nothing about a bad one. First measure the real one, then build one like it.
9. **Test what a change touches, not only what it is for.** The single packets were made for the picture and stopped the sound. Every test had switched the sound off, so that it did not disturb.
10. **Compare in turn, and more than once.** What was measured once, one after the other, compares two moments and not two things. And a result that does not fit is looked into, not explained away.

## Where we are

As of 2027-01-02. Everything described here is on `main` and on the [live site][live].

| Part | State | How it was checked |
| --- | --- | --- |
| Your programs on 25.3.0 (`run`, `open`, `test`, `compare`, `menu`) | in use | on Fedora 43, by the tests below and by use on a real computer |
| Control desk and your own copy inside the public site | in use | 17 checks before every update, on the local and on the live page |
| Other nodes: programs, windows, desktop, sound, files | in use on three real computers | between three Fedora 43 containers in every direction; its speed on the real ones is measured below |
| Task manager, connections, history, messages | in use on three real computers | with made-up and real journals; graphics cards only by made-up files of the kernel and by use |
| What comes again and again, with its service | new on 28 December | with a real systemd in a container; not yet confirmed by use on the real nodes |
| Several ways to each node | new on 28 December | between containers with two networks: address cut off, another computer at the address, only another node left, and back. On the real nodes, 28 December 16:46 (UTC): both have 6 ways that work, see below. Link-local IPv6 found no network there |
| The network in one picture, and connecting a card again | new on 28 December | the picture between containers; what `nmcli` 1.54 prints and how it refuses, with the real NetworkManager; connecting a card again only with a stand-in, because containers have no Wi-Fi. On the real nodes, 28 December 17:43 (UTC): both cards of each node were seen, and 7 of 9 ways to ws24 worked |
| One view at a time, and cards that keep dropping out | new on 28 December | the page in a browser at three window heights; the count with made-up times and a made-up journal between containers. Not yet on the real nodes |
| Windows between nodes without the forwarding of ssh | new on 28 December | between three containers in all six directions, with forwarding allowed and with all of it forbidden; about 300 starts of a program. Two of them ended with an error of the X server that did not come again and is not explained; the message names it now. On the real nodes, 28 December 19:48 (UTC): all six directions work, and both ssh servers did not pass windows on by themselves, which confirms the cause |
| Copy and paste with a node's desktop | new on 28 December | between containers, with Chromium and Firefox, alone and inside another page: an editor, a terminal, 700,000 characters, too much, and no text. Confirmed by its owner in real use on 28 December |
| Through another node without forwarding; copies that never stay half | new on 28 December | between containers, see [the test](#do-detours-ideas-work-here-a-test). On the real nodes, 28 December 21:01 (UTC): 5 of 8 ways through another node work. Since 21:47 the reasons of the other 3 are known: two lead into a tunnel that Darkhouse is not in, and for one ws24 found nobody at an address in its own Wi-Fi |
| Where a slow sign-in spends its time | new on 28 December | between containers, with a slow start file on one of them. On the real nodes, 28 December 21:47 (UTC), nothing was slow |
| Installation with one command | new on 29 December | 78 checks with real Docker before every publication, on GitHub: ports taken, a second copy, changes of your own, no Internet, a version that cannot be built, removal. Also through ssh, from a container, and on lighthouse, where it updated the copy that was there. Not yet with SELinux: Docker on lighthouse does not use it, and on ws24, which does, only `--check` has run |
| The live picture on a way that changes; `node audit` | new on 30 December | with a made-up link and a real X server, old and new version one after the other, see below; the same decisions with a clock of their own before every update; the page with a node behind a way of 5 and one of 30 Mbit/s. On the real nodes, 30 December 15:19 (UTC), it failed at a circle of ways. At 15:46 (UTC) it ran through and named what each node is short of, see [above](#how-we-got-here) |
| Who holds a computer up, the proof, limits, restart | new on 30 December | with made-up loads on a second computer in a container: one that computes, one that writes. Both were named, and proven for the right reason. Restart, pause, end, "goes on even if the experiment is killed" before every update. The limit: a real systemd moved the processes into a group of their own, but the kernel of that test has no such control, so whether it really slows down is read back and said on your computers; not yet seen there. On the real nodes, 30 December 17:29 (UTC), `node why` named who used most: on ws24 Firefox (105 % of one processor) and OpenCode (49 % and 24 %), with its monitor in standby; on Darkhouse Firefox (148 %). At 18:33 (UTC) again: Firefox 164 % and OpenCode 111 % on ws24. A program in a terminal is held without a signal: tested with a real shell and terminal, also when the experiment is killed in the middle, and on lighthouse on 30 December at 19:25 (UTC), by the tests |
| Standby, half the size, a quicker start | new on 30 December | with a real X server that was told to be in standby, and on made-up links, see below. Not yet on the real nodes |
| An even picture: the rule of WebRTC, VP9, short hold-ups evened out, stops counted | new on 30 December | old and new versions one after the other on a way of 2 Mbit/s and on two that behave like a Wi-Fi, see below; the page in Chromium and in Firefox 162, each picture compared with the original. Not yet on the real nodes: the next time that you look at a desktop there, `node picture` says how it was |
| The picture in single packets; a film that suits the way and the computer; pictures packed while the next one is read | new on 30 December | on a made-up link like the real one, against the versions of 27 and 30 December, see below; in Chromium and Firefox; with a firewall at both ends, without any UDP, and with UDP that breaks in the middle: then ssh takes over after 2.5 s, and nothing is missing. On the real nodes, 31 December 14:13 (UTC), with a made-up video of 30 pictures/s: ws24 19.3 pictures/s and 1 stop, through ssh alone 13.2 and 13 stops, with 30 of 100 packets lost; Darkhouse 11.2 and none, through ssh alone 10.2 and 3, with none lost. So there the processor is the limit. After the update of that evening, 19:31: Darkhouse 23.4 and none, through ssh 24.9 and none; ws24, which was short of processors, disk and memory, 6.5 and 15, through ssh 10.5 and 12 |
| Half the work for a picture; sound in single packets, without holes; what a program uses the processor for | new on 31 December | on a node as slow as Darkhouse, in Chromium and Firefox, with the sound on: what comes out of the speakers was recorded, and holes were counted in that. On the real Darkhouse: 23.4 pictures/s with a made-up video, see above. There, in 2176 s of sound, 18 holes, 2.1 s at most |
| Packets that need fewer turns at the processor; who started a program from another node; your own copy of the page when the public one gets no permission | new on 31 December, evening | on a crowded test node, two rounds in turn: 23.4 and 23.2 pictures/s in packets, 23.0 and 22.1 through ssh. Before: 21.4 and 24.5. A made-up search that came through ssh was named with the program that had asked for it. On five made-up links the picture, and in both browsers the sound, were as good as before. On the real nodes, 31 December 22:25 (UTC): packets at least as quick as ssh, the searches on Darkhouse named with ws24, and your own copy opened after 45 s |
| Why the picture stood still; `node film`; who asks a busy service; searches in the journal that end | new on 31 December, night | the film, the program that sends it, or the helper here was paused for 0.6 s again and again: 9 of 10, 7 of 11 and 1 of 1 stops got the right reason, and the others were called late. `node film` with a made-up driver, since no test computer has a graphics card. On the real nodes, 1 January 01:36 (UTC): the searches took the disk no longer, and `node film` answered for ws24 and Darkhouse. On 1 January the views of Darkhouse came with reasons, see above. That the browser had no time is new: it was paused for 0.6 s, and 7 of 7 stops said so. On lighthouse since 1 January, 13:54 (UTC), and no view with it was over yet |
| Sound that follows the picture without other tones | new on 1 January | a tone of 440 Hz, recorded from Firefox, see above. On the worst way of the tests, which carries 0.6 Mbit/s and stands still at times, there was one hole of 0.26 s in 20 s. Speech and music were only tried as numbers, and nobody has listened yet |
| A film with half the size, made sharper here | new on 1 January | photographs in motion, 800 to 2500 kbit/s: 0.8 to 1.4 dB nearer to the original, and 0.32 of its detail instead of 0.19. With the whole size it was 0.42. It works in Chromium and Firefox, without a real graphics card so far. On lighthouse it was off after the first picture until 1 January, 14:29 (UTC), see above. Where WebGL 2 is missing or takes too long, it looks as before, and `node picture` says so. On lighthouse it takes too long, 60 to 96 ms for each picture, so it is off there. The line below the picture says when it is used |
| Half the size of the film as soon as the whole one costs pictures | new on 1 January | on a node made 4 times slower, two rounds each: 24.1 and 25.3 pictures/s, 21.3 and 20.6 before. Made 6 times slower it had half the size before, and made as many as now, about 20. What is lost: fine details while something moves. On the real nodes, 1 January 13:54 (UTC), with a made-up video: Darkhouse 23.3 and 13.6 pictures/s in packets while its owner watched a film there as well, ws24 15.6 and 25.1. Both vary more with what else runs there than with this |
| A film with three quarters of the size, where the processor is too slow for the whole one | new on 2 January | on a node made 3.5 times slower, six rounds in turn: 22.0 to 23.1 pictures/s, 22.5 to 23.4 before, and as few stops. Letters: packed and unpacked with the real encoder, and compared with the original. It needs libyuv on that node. On Darkhouse: 25 ms for each, 32 for the whole size. Since 2 January, 14:22 (UTC), it comes back sooner: in four pairs in turn on a wide way, 70 s each, half the size was not used any more, where it had been for most of the time. That costs 0.4 pictures/s: 21.9 instead of 22.3. On a node 5 times slower half the size is still used most, with 19.7 pictures/s instead of 20.5. On a narrow way nothing changes |
| Firefox is told to ask for films that the card can unpack; the sharpening says how long it takes | new on 2 January | the setting: in a second Firefox on the real Darkhouse, which then asked for H.264 and not for VP9 or AV1. The command that writes it: with made-up profiles. The time: with made-up ones, and in Firefox. On the real Darkhouse since 2 January, 12:58 (UTC): avc1, and the card unpacks the film |
| A view that is still open is listed; nothing is measured beside it; late packets are not sent twice | new on 1 January | with a real view between two test computers, and with made-up ways, see above. On a way that loses 5 of 100 but swaps none, old and new were equal in four rounds. On the real nodes, 1 January 14:29 (UTC): the open view of Darkhouse was listed, and nothing was measured beside it. ws24 has no late packets |
| Packed sound; a helper that is renewed | new on 30 December; from the 31st, 14:06 to the next update, no sound came through | on a real network card of a container, limited by the kernel to 2 and 3.5 Mbit/s, see below; a tone of 440 Hz arrives as one, unpacked by Chromium and by Firefox. An old helper, new files under it, the same error as on the real nodes, and `renew`: then it was gone |

How the three real nodes reach each other, measured from lighthouse on 28 December 2026 at 16:46 (UTC). Time is that of a whole sign-in, not of a ping:

| To | Mesh, the usual address | Directly over Wi-Fi | Other tunnels | Through the other node |
| --- | --- | --- | --- | --- |
| ws24 | 1.1 s | 0.8 s | 1.3 s, twice | 5.6 s and 5.2 s |
| Darkhouse | 1.6 s | 1.8 s and 1.6 s | none | 3.5 s, 3.8 s and 4.7 s |

So each has at least two reserves that need no other node.

**Works**
- Programs run on the real 25.3.0 release, built from its tag, in resizable windows or inside a terminal.
- `test all` covers every program in the menus, except those that belong to the desktop itself.
- Links, sign-in pages, password questions, crashes and unsaved work are handled, and each failure says why.
- `compare` opens a failed program on your own X server too, and says whether 25.3.0 can be the cause.
- `test editors` types and saves in Kate, KWrite, Mousepad, GNOME Text Editor, gedit, xed, Pluma, Geany, FeatherPad
  and LibreOffice Writer. All ten passed on 25.3.0 in the Fedora 43 container this project is developed in. Your own results are on the page.
- The desk manages other nodes too, and a window can open on any node from any node. Tested between three Fedora 43 computers in containers, in every direction.
- The desktop of a node is live in the page, with sound. Measured with a film full of detail, 1280×720 at 60 pictures/s, filling the screen of a node:

  | Connection between two containers on one computer with two processors | Before | Now |
  | --- | --- | --- |
  | direct | 9 to 11 pictures/s | 48 to 52 pictures/s |
  | direct, with the compositor of Xfce | not measured | 35 to 51 pictures/s in 80 s; once 17 in an earlier run |
  | 25 Mbit/s, 8 ms each way | not measured | 19 to 27 pictures/s |
  | 4 Mbit/s, 40 ms each way | not measured | up to 9 pictures/s |

  On a real node (Darkhouse, a video in Firefox) the page showed 10 pictures/s at 6 Mbit/s. `node speed` found the reason there on 27 Dec at 22:45 (UTC):

  | Real node | Connection | Reads its desktop in | Single picture | Film |
  | --- | --- | --- | --- | --- |
  | Darkhouse, load 6.2 on 4 cores, 1280x720 | 10.3 Mbit/s | 46 ms | 12 ms | 34 ms |
  | ws24, load 6.8 on 4 cores, 1600x900 | 3.3 Mbit/s | 98 ms | 19 ms | 72 ms |

  So reading was slowest on both, and at ws24 the connection is slow as well. Since then the X server writes the picture into shared memory ([MIT-SHM][s-shm]) instead of
  sending it through a socket. Here, with three more programs that kept a node's two processors busy: 10 to 22 pictures/s before, 26 to 35 now.
  Measured again at 23:10 (UTC): Darkhouse reads its desktop in 6 ms instead of 24, ws24 in 12 ms instead of 60, both measured one after the other. For ws24, at 4.7 Mbit/s and load 7.8, the connection and packing are now the limit.

  The effect of a slow connection alone, before shared memory.
  Measured one after the other on the same crowded computer, which also played and showed the video:

  | Connection | Single pictures | Film, chosen by the node |
  | --- | --- | --- |
  | 6 Mbit/s, 15 ms each way | 5 to 13 pictures/s, 5 Mbit/s | 22 to 32 pictures/s, 1 to 5 Mbit/s |
  | 4 Mbit/s, 40 ms each way | 3 to 9 pictures/s, 3 to 4 Mbit/s | 20 to 33 pictures/s, 1 to 3 Mbit/s |
  | 25 Mbit/s, 8 ms each way | 15 to 28 pictures/s, 13 Mbit/s | 25 to 34 pictures/s, 5 to 9 Mbit/s |

  What stood still was exact, dot by dot, after 9 s at 6 Mbit/s. The same speed was not yet seen on real nodes: `scripts/xlab.sh node speed` prints yours.

  When the way changes. Measured on 30 December with a moving test picture, 1000x600 with noise, at 30 pictures/s, on a made-up link. Each number is the average of the last 12 s:

  | The way | Before | Now |
  | --- | --- | --- |
  | 20 Mbit/s, steady | 22 pictures/s, 18.9 Mbit/s, single pictures | 26 pictures/s, 7.4 Mbit/s, mostly film |
  | the same, but after 12 s it takes 90 ms instead of 5 | 21 pictures/s, **0.5 Mbit/s** | 30 pictures/s, 9.1 Mbit/s |
  | the same, but only 1.5 Mbit/s for 6 s, then as before | 26 pictures/s, **1.4 Mbit/s** | 26 pictures/s, 7.7 Mbit/s |
  | the same, but it stands still for 0.4 s every 5 s | 29 pictures/s, 6.6 Mbit/s | 29 pictures/s, 8.0 Mbit/s |
  | 5 Mbit/s, 20 ms | **6 pictures/s**, 5.0 Mbit/s | 25 pictures/s, 3.6 Mbit/s |
  | the same, and a browser that needs 50 ms for each picture | **6 pictures/s**, 5.0 Mbit/s | 16 pictures/s, 2.7 Mbit/s |

  A film shows the same detail with fewer Mbit/s than single pictures, so compare those only within one kind.

  When the way is narrow. Measured on 30 December on made-up links; the first two rows are the middle of 5 times:

  | 1.8 Mbit/s, 8 ms, as measured on the real nodes | Before | Now |
  | --- | --- | --- |
  | until the program runs there | 1.4 s | 0.5 s |
  | until the first picture is there | 1.9 s | 0.6 s |
  | what is sent for that | 226 kB of program, 110 kB of picture | 34 kB and 17 kB |
  | pictures in the first second, at 2 Mbit/s | 3 to 4 | 18 to 19 |

  How late the picture is, with the sound on. Measured on 30 December: a window on the node shows the time, and the page compares it with the clock. 2 Mbit/s, a picture that zooms, with noise in it; three times each:

  | Version | The middle of all pictures is late by | New pictures/s |
  | --- | --- | --- |
  | 30 December, 15:41 (UTC) | 8.3 s, 9.4 s and 0.4 s | 1, 1 and 4 |
  | 17:27 (UTC), half the size | 0.5 s, 0.7 s and 0.6 s | 5, 4 and 5 |
  | now, with packed sound | 0.3 s, three times | 10, 9 and 10 |

  A film with half the width and height, for a picture that zooms, 1280x720. SSIM says how close it is to the original; 1 is the same:

  | Told to take | Whole size | Half the size |
  | --- | --- | --- |
  | 700 kbit/s | takes 1,631, SSIM 0.886 | takes 739, SSIM 0.883 |
  | 1,800 kbit/s | SSIM 0.898 | SSIM 0.906 |
  | 4,000 kbit/s | SSIM 0.932 | SSIM 0.920 |

  A picture that only moves sideways is a little better in whole size at every rate (0.963 to 0.968, against 0.959 to 0.962). So the node changes to half only when a whole one does not fit.

  The same with photographs in motion, with a new scene every 4 s, which is closer to a real video. PSNR in dB, more is better:

  | Told to take | VP8, half the size | VP8 | VP9, half the size | VP9 |
  | --- | --- | --- | --- | --- |
  | 300 kbit/s | 30.3 | 30.3, but takes 502 | 33.1 | 32.1 |
  | 500 kbit/s | 32.2 | 31.0 | 34.6 | 34.9 |
  | 800 kbit/s | 33.8 | 34.2 | 35.6 | 36.8 |
  | 1,400 kbit/s | 35.2 | 36.3 | 36.4 | 38.2 |
  | 2,500 kbit/s | 36.3 | 37.9 | 37.1 | 39.3 |

  How even the picture is. Measured on 30 December: that video on a node, 1280x720 at 30 pictures/s, 24 s for each, twice, the versions in turn. A stop is more than 0.2 s without a new picture. The last two ways change their speed and stand still for up to 0.25 s now and then, as a Wi-Fi does:

  | The way, as measured | Version | Pictures/s | Stops, the longest | PSNR |
  | --- | --- | --- | --- | --- |
  | 1.8 Mbit/s | 27 December, 23:08 (UTC) | 29 and 26 | 2 and 5, 2.3 s | 38.4 and 37.4 |
  | | 30 December, 18:27 (UTC) | 26 and 25 | 9 and 9, 0.4 s | 38.0 and 38.6 |
  | | now, four times | 28 to 29 | 1, 3, 1 and 4, 0.6 s | 39.4 to 40.1 |
  | 1.8 Mbit/s with hold-ups | 27 December | 19 and 23 | 5 and 7, 7.8 s | 34.1 and 35.4 |
  | | 30 December, 18:27 (UTC) | 27 and 27 | 7 and 8, 0.5 s | 37.6 and 37.5 |
  | | now | 28 and 30 | 3 and 0, 0.3 s | 39.1 and 39.0 |
  | 6 Mbit/s with hold-ups | 27 December | 25 and 29 | 5 and 4, 3.3 s | 40.0 and 40.2 |
  | | 30 December, 18:27 (UTC) | 29 and 28 | 1 and 3, 0.4 s | 41.6 and 41.2 |
  | | 22:34 (UTC) | 29 and 29 | 1 and 1, 0.3 s | 41.9 and 41.9 |

  The same on ways that lose packets, as the real one does, and with a node that is five times slower than the test computer, about as slow as Darkhouse. Measured on 30 December, 25 s for each, twice, the versions in turn.
  "Stops" are those that the page shows after it has evened them out, up to 0.7 s; the two oldest versions did not do that:

  | The way: one ssh connection carries | Version | Pictures/s | Stops of more than 0.2 s | PSNR |
  | --- | --- | --- | --- | --- |
  | 0.7 Mbit/s (3 of 100 lost, stands still for 0.2 to 0.5 s every 6 s) | 27 December, 21:25 (UTC) | 2.0 and 1.9 | 43 and 45 | 37.7 and 37.7 |
  | | 27 December, 23:08 (UTC) | 3.6 and 3.0 | 38 and 34 | 35.4 and 38.6 |
  | | 30 December, 22:34 (UTC) | 21.7 and 23.5 | 7 and 8 | 35.8 and 36.0 |
  | | now | 24.9 and 25.2 | 1 and 2 | 36.4 and 36.5 |
  | 0.2 to 0.3 Mbit/s (5 of 100 lost, stands still for 0.2 to 0.6 s every 8 s) | 27 December, 21:25 (UTC) | 0.6 and 0.7 | 15 and 16 | 38.0 and 36.5 |
  | | 27 December, 23:08 (UTC) | 0.5 and 0.5 | 11 and 12 | 41.1 and 40.1 |
  | | 30 December, 22:34 (UTC) | 0.3 and 4.8 | 6 and 26 | 38.7 and 33.6 |
  | | now | 24.8 and 24.4 | 2 and 1 | 32.8 and 32.9 |

  A node whose processor is the limit. Measured on 31 December, the same video, 24 s for each, twice, the versions in turn. The first node is slowed down until the version before made as many pictures as on the real Darkhouse (11.2).
  On the second one six more busy threads want the same two processors. A stop is again more than 0.2 s after evening out:

  | The node | Version | Pictures/s | Stops, the longest | PSNR |
  | --- | --- | --- | --- | --- |
  | as slow as Darkhouse | 30 December, 22:43 (UTC) | 10.7 and 11.0 | 5 and 3, 0.3 s | 38.3 and 38.1 |
  | | now | 18.6 and 17.8 | none | 36.8 and 37.0 |
  | slow, and crowded | 30 December, 22:43 (UTC) | 11.9 and 11.5 | 5 and 17, 0.4 s | 38.0 and 37.9 |
  | | now | 18.8 and 17.3 | none | 37.1 and 36.9 |

  The sound of the version before: none. Now, recorded for 12 s from the speakers behind Firefox, a tone of 440 Hz: no hole on the slow node; on a way that loses 5 of 100 packets one of 0.2 s, at the start.
  Sharpness costs a little: the slowest nodes now get VP8 with half the size, which needs least of the processor. What stands still becomes exact as before.
- A window from another node: 17 to 18 MB/s and 0.4 to 0.5 ms for a question and its answer, with data that cannot be packed. Through the forwarding of ssh it was 19 MB/s and 0.1 to 0.3 ms. So it is a little slower, but it does not depend on the ssh server's settings. Between containers on one computer.
- The task manager costs little while it is open, and nothing after, unless "Record all the time" is on. Measured on the real nodes on 28 Dec at 15:00 (UTC) by `scripts/xlab.sh node cost`:

  | Real node | Processes | One look, every 2 s | Of one processor |
  | --- | --- | --- | --- |
  | lighthouse | 159 | 39 ms | 2.2 % |
  | ws24 | 163 | 61 ms | 3.3 % |
  | Darkhouse | 169 | 54 ms | 2.9 % |

  Open files of busy programs are probably most of it: in a test, 20 busy processes with 0, 300 and 1,000 open files each cost 3, 18 and 56 ms.
- The control desk at the top of the page starts and manages programs, tools and settings, through a helper on your computer.
- Every update passes 17 checks before it counts as done, on the local copy and on the live site. Evidence is in [notes/](notes/).

**Known limits**
- Tested on Fedora 43 with Xfce. Other systems with Docker and X11 should work, but nobody has reported on them yet.
- Two copies of this project cannot run at the same time: Docker knows both by the same name.
- The public site asks for the storage at port 8000 itself. Where that port belongs to another program, only your own copy shows your notes and results.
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
| dnfdragora | stops with a `DaemonError`, whatever its package service answered. On lighthouse that service is switched off ("masked"), so it does not start on the installed X server either. The same version opened in a test on another Fedora 43 | not a matter of XLibre. `xlab.sh` asks that service itself and says its reason. If it is masked and you want it back: `sudo systemctl unmask dnf5daemon-server`. Messages "XLibre 25.3.0 window" about dnf5daemon-server during an update came from the tests of this project until 2 January 2027, and not from dnfdragora. Fedora has [similar reports][dnfdragora] |
| gparted | stops your disks from being mounted while it runs | close it normally; `scripts/xlab.sh leftovers` checks |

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
| 7 | **What you type in single packets too** | It still waits behind every lost packet |
| 8 | **A higher priority for the live picture**, through [rtkit][s-rtkit] | On a crowded test computer it hardly waited for its turns any more, 0.1 instead of 18 to 28 ms for each picture. But that gave 14 % more pictures once, 13 % more once, and 8 % less once, so the gain is not proven. Not built: the kernel ends a program with such a priority that computes for 0.2 s without a pause, and a slow node may need that long for a large part |
| 9 | **Look less often at the open files of busy programs** in the task manager | In a test they were most of its cost, and real programs hold many |
| 10 | **Push instead of polling** for the test results in step 1, which ask every 3 s. The control desk no longer does | Faster and quieter |
| 11 | **Split `xlab.sh`**, and run ShellCheck on every push | The tests cover its decisions, not the windows |
| 12 | **More unit tests for `control.py` and `node_agent.py`** | They start and end programs. Unit tests run 19 % and 20 % of them, against 52 % of all Python; the browser tests are not counted in that |
| 13 | **Browser tests and a look for outdated packages on GitHub** | Both run only on the computer of whoever publishes |
| 14 | **Split `control.py` and move the styles out of `App.jsx`** | 1,485 lines, and one line of 5,600 characters |

## Sources

What this project relies on, in the words of those who made it. Each quote was compared with the original between 2026-12-27 and 31.

| What it is about | Source | Quote |
| --- | --- | --- |
| the group `docker` | [Docker, after installing][s-dockergroup] | "grants root-level privileges to the user" |
| a download that is cut off must do nothing | [Docker's own install.sh][s-getdocker] | "wrapped up in a function so that we have some protection" |
| 25.3.0 is a beta | [XLibre 25.3 changes][changes] | "We released 25.3.0 on 2026-12-21 as the first beta of the 25.3 series." |
| what Xnamespace does | [Xnamespace.md][s-ns], XLibre | "This extension separates clients into several namespaces" |
| the page asks, the node answers | [RFC 6143][s-vnc], The Remote Framebuffer Protocol, section 3 | "The update protocol is demand-driven by the client." |
| the X server says what changed | [DAMAGE extension][s-damage], X.Org | "reasonably efficient in the face of server-client latency" |
| small pictures quickly | [libjpeg-turbo][s-jpeg], README | "uses SIMD instructions to accelerate baseline JPEG compression and decompression" |
| the film | [RFC 6386][s-vp8], VP8, section 2 | "VP8 works exclusively with an 8-bit YUV 4:2:0 image format." |
| the better film | [Live encoding with VP9][s-vp9live], Google | "Speed 5 to 8 should be used for live / real-time encoding." |
| how much more a film may get | [WebRTC's rule][s-gcc], IETF draft, section 5.5 | "the estimate is increased by at most 8% per second" |
| why ssh alone was not enough | [RFC 9438][s-cubic], CUBIC, abstract | "default TCP congestion control algorithm by the Linux, Windows, and Apple stacks" |
| what is lost goes out again at once | [RFC 9002][s-quic], QUIC Loss Detection, section 4.2 | "includes necessary frames in a new packet with a new packet number" |
| ssh to sign in, UDP for the rest | [Mosh][s-mosh] | "Then Mosh runs the mosh-server remotely and connects to it over UDP." |
| searches that hold nobody up | [ionice manual][s-ionice], idle class | "will only get disk time when no other program has asked" |
| the sound of the speakers | [pacat manual][s-monitor], PulseAudio | "can be used to specify the default sink, source and monitor respectively" |
| packing it | [RFC 6716][s-opus], Opus, abstract | "This document defines the Opus interactive speech and audio codec." |
| unpacking it in the browser | [WebCodecs][s-codecs], W3C | "Returns a promise indicating whether the provided config is supported" |
| recording it | [PulseAudio simple API][s-simple] | "designed for applications with very basic sound playback or capture needs" |
| the same with PipeWire | [pipewire-pulse manual][s-pw] | "This daemon is a drop-in replacement for the PulseAudio daemon." |
| silence until you click | [Web Audio API][s-audio], W3C | "A user agent may disallow this initial transition" |
| a changed key stops everything | [ssh_config manual][s-ssh], OpenSSH | "refuses to connect to hosts whose host key has changed" |
| a node is not its address | [Reticulum manual][rnsmanual] | "destinations are allowed to move around the network at will" |
| the same key at another address | [ssh_config manual][s-ssh], OpenSSH | "Specifies an alias that should be used instead of the real host name" |
| attempts one after another | [RFC 8305][s-eyeballs], Happy Eyeballs, section 5 | "One recommended value for a default delay is 250 milliseconds." |
| what is copied stays with its program | [ICCCM][s-icccm], X.Org, section 2 | "Each selection is owned by a client and is attached to a window." |
| when a page may copy | [Clipboard API][s-clip], MDN | "Writing requires either the `clipboard-write` permission or transient activation." |
| windows do not need the forwarding of ssh | [sshd_config manual][s-penalty], X11Forwarding | "disabling X11 forwarding does not prevent users from forwarding X11 traffic" |
| a dead path is noticed by missed packets | [RFC 5880][s-bfd], Bidirectional Forwarding Detection, section 6.8.4 | "the number of packets that have to be missed in a row" |
| a way that comes and goes | [RFC 2439][s-flap], BGP Route Flap Damping, section 4.2 | "the value below which a suppressed route will now be used again" |
| what must not be folded away | [Accordion][s-accordion], GOV.UK Design System | "Do not use an accordion for content that all users need to see." |
| folded parts stay as you left them | [Accordions for complex content][s-fold], Nielsen Norman Group | "should remain in that state until the user changes it" |
| what is read first | [How do people read dashboards?][s-read], Tableau, 2026 | "Titles, text headers and BANs were consistently visited early" (BAN: a big number) |
| views, and what stays outside them | [Progressive Disclosure][s-disclose], J. Nielsen, 2006 | "Initially, show users only a few of the most important options." |
| tabs with the keyboard. Here Enter opens one, because a desktop would start to be sent at once | [Tabs pattern][s-tabs], W3C ARIA Authoring Practices | "It is recommended that tabs activate automatically when they receive focus" |
| nodes first, details on demand | [The Eyes Have It][s-eyes], B. Shneiderman, 1996 (ISBN 0-8186-7508-X) | "Overview first, zoom and filter, then details-on-demand" |
| a page of measurements should be quick to read | [Grafana, best practices for dashboards][s-grafana] | "should reduce cognitive load, not add to it" |
| what is worth a line at the top | [Site Reliability Engineering][s-sre], chapter 6 | "Your monitoring system should address two questions: what’s broken, and why?" |
| a card without the Internet comes last | [NetworkManager.conf][s-nmconn], connectivity | "get a penalty of +20000 to the route-metric" |
| connections without a sign-in count against you | [sshd_config manual][s-penalty], PerSourcePenalties | "how long to refuse clients that disconnect without attempting authentication" |
| terminals that survive | [tmux manual][s-tmux] | "may be detached from a screen and continue running in the background" |
| Wayland asks the person first | [ScreenCast portal][s-portal] | "presenting a dialog letting the user do the selection" |
| what a step waited for | [Pressure stall information][s-psi], Linux | "share of time in which at least some tasks are stalled" |
| that does not say who is to blame | [a discussion of the kernel developers][s-psiwho], July 2026 | "PSI intentionally does not attribute pressure to individual tasks." |
| who waited for a processor | [scheduler statistics][s-sched], Linux | "time spent waiting on a runqueue (in nanoseconds)" |
| holding a program without a signal | [control groups][s-cgroup], Linux, cgroup.freeze | "Processes in the frozen cgroup can be killed by a fatal signal." |
| look at each thing that can run short | [the USE method][s-use], B. Gregg | "For every resource, check utilization, saturation, and errors." |
| one picture a second in standby | [present_fake.c][s-fake], XLibre 25.3.0 | "in which case we want a large interval here: 1Hz" |
| rather small than standing still | [MediaStreamTrack Content Hints][s-hint], W3C | "Degrade resolution in order to maintain framerate." |
| each packet of sound brings the one before it again | [RFC 2198][s-red], RTP Payload for Redundant Audio Data, section 1 | "the missing information may be reconstructed at the receiver from the redundant data" |
| what the graphics card can unpack in Fedora | [Hardware Video Acceleration][s-vaapi], Fedora | "Free video formats (e.g. VP8/VP9/AV1) should be accelerated out of the box." |
| the X server makes the desktop small | [the X Rendering Extension][s-render], section 11, "bilinear" | "Linear interpolation in two dimensions" |
| why Wi-Fi can stay at 54 Mbit/s | [mlme.c][s-mlme], Linux 6.18 | "WEP/TKIP use, limiting to legacy" |
| what a message is | [journal fields][s-journal], systemd | "The human-readable message string for this entry." |
| why reports of a crash were empty | [journalctl][s-jctl], systemd | "Fields larger than 4096 bytes are encoded as" null |
| a way may have become longer: empty it, and measure again | [BBR][s-bbr], IETF draft, section 4.1.3.3 | "to obtain a timely and accurate BBR.min_rtt sample while the queue is drained" |
| a full way answers late | [RFC 7567][s-aqm], section 1.2 | "One major source of delay is the buildup of queues in network devices." |
| how long the way to a node is | [ss][s-ss] | "rtt is the average round trip time" |
| reading while recording | [Write-Ahead Logging][s-wal], SQLite | "readers do not block writers and a writer does not block readers" |
| the ground of the towers | [Treemap][s-tree], d3 | "recursively subdivides area into rectangles according to each node’s associated value" |
| unreliable tests | [Romano and others, 2021][flaky], *An Empirical Analysis of UI-based Flaky Tests* | "We analyze 235 flaky UI test samples found in 62 projects" |

Books for the background, not quoted here. The numbers were looked up in Open Library:

- *SSH, The Secure Shell: The Definitive Guide*, 2nd edition, O'Reilly 2005, [ISBN 978-0-596-00895-6](https://openlibrary.org/isbn/9780596008956): keys, forwarding, jump hosts.
- *Unix Network Programming, Volume 1: The Sockets Networking API*, 3rd edition, Addison-Wesley 2003, [ISBN 978-0-13-141155-5](https://openlibrary.org/isbn/9780131411555): connections, buffers and delays.

## Work on it

```bash
node scripts/test_xnamespace_logic.mjs                      # the labs' logic
bash scripts/test_xlab.sh                                   # how xlab.sh judges; most cases were once a mistake
bash scripts/test_install.sh                                # what install.sh says; with "real" it installs and removes for real
npm ci && npm run build                                     # the page
LOCAL_URL=http://127.0.0.1:8080/ npx playwright test        # the page in a browser
```

`scripts/ship.sh` applies a patch, runs every check, publishes, and restores the old files if a check fails before the
commit. It takes a patch and its SHA-256. A patch that arrived incomplete is refused before anything changes. [README.txt](README.txt) lists the other scripts, what is stored on your computer, and how to undo things.
A version that is live already gets no second evidence file when it is shipped again.

## License

[MIT](LICENSE). `scripts/gpu_use.py` is adapted from gputaskman, © 2026 Scott Hanselman, MIT as well; its notice stands in that file. The packages and
container images that are downloaded have licenses of their own.

[changes]: https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
[x11docker]: https://github.com/mviereck/x11docker
[xpra]: https://github.com/Xpra-org/xpra
[rfc9002-probe]: https://www.rfc-editor.org/rfc/rfc9002#section-7.5
[dnfdragora]: https://bugzilla.redhat.com/show_bug.cgi?id=2299679
[dogtail]: https://github.com/vhumpa/dogtail
[live]: https://swipswaps.github.io/xlibre-25-3-explainer/
[s-docker]: https://docs.docker.com/engine/install/
[s-dockergroup]: https://docs.docker.com/engine/install/linux-postinstall/
[s-dockerproxy]: https://docs.docker.com/engine/cli/proxy/
[s-lna]: https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Local_network_access
[s-ff-lna]: https://support.mozilla.org/en-US/kb/control-personal-device-local-network-permissions-firefox
[s-ns]: https://github.com/X11Libre/xserver/blob/master/doc/Xnamespace.md
[s-vnc]: https://www.rfc-editor.org/rfc/rfc6143#section-3
[s-damage]: https://xorg.freedesktop.org/archive/current/doc/damageproto/damageproto.txt
[threejs]: https://threejs.org/docs/
[d3js]: https://d3js.org/d3-scale/time
[s-tree]: https://d3js.org/d3-hierarchy/treemap
[s-journal]: https://www.freedesktop.org/software/systemd/man/latest/systemd.journal-fields.html
[s-jctl]: https://www.freedesktop.org/software/systemd/man/latest/journalctl.html
[s-ss]: https://man7.org/linux/man-pages/man8/ss.8.html
[s-sctl]: https://man7.org/linux/man-pages/man1/systemctl.1.html
[s-perf]: https://man7.org/linux/man-pages/man2/perf_event_open.2.html
[s-wal]: https://www.sqlite.org/wal.html
[gputaskman]: https://github.com/shanselman/gputaskman
[s-pidfd]: https://man7.org/linux/man-pages/man2/pidfd_open.2.html
[s-shm]: https://www.x.org/releases/current/doc/xextproto/shm.html
[s-vp8]: https://www.rfc-editor.org/rfc/rfc6386
[s-vp9live]: https://developers.google.com/media/vp9/live-encoding
[s-gcc]: https://datatracker.ietf.org/doc/html/draft-ietf-rmcat-gcc-02
[s-jpeg]: https://github.com/libjpeg-turbo/libjpeg-turbo/blob/3.1.3/README.md
[s-monitor]: https://github.com/pulseaudio/pulseaudio/blob/master/man/pacat.1.xml.in
[s-simple]: https://www.freedesktop.org/software/pulseaudio/doxygen/simple.html
[s-pw]: https://docs.pipewire.org/page_man_pipewire-pulse_1.html
[s-audio]: https://webaudio.github.io/web-audio-api/#AudioContext
[s-ssh]: https://man.openbsd.org/ssh_config#StrictHostKeyChecking
[s-tmux]: https://github.com/tmux/tmux/blob/master/tmux.1
[s-portal]: https://github.com/flatpak/xdg-desktop-portal/blob/main/data/org.freedesktop.portal.ScreenCast.xml
[jev]: https://github.com/swipswaps/opencode-deepseek-jev
[rns]: https://github.com/markqvist/Reticulum
[rnstransport]: https://github.com/markqvist/Reticulum/blob/master/RNS/Transport.py
[rnsmanual]: https://reticulum.network/manual/understanding.html
[nebula]: https://github.com/slackhq/nebula
[nebularelay]: https://nebula.defined.net/docs/config/relay/
[s-bfd]: https://www.rfc-editor.org/rfc/rfc5880#section-6.8.4
[s-selinux]: https://bugzilla.redhat.com/show_bug.cgi?id=2540774
[s-flap]: https://www.rfc-editor.org/rfc/rfc2439#section-4.2
[s-rebind]: https://en.wikipedia.org/wiki/DNS_rebinding
[s-clutter]: https://scholarworks.aub.edu.lb/items/55099c15-c986-4d34-b3ac-c2e5b46ee9da/full
[s-accordion]: https://design-system.service.gov.uk/components/accordion
[s-fold]: https://www.nngroup.com/articles/accordions-complex-content/
[s-read]: https://www.tableau.com/blog/research-how-do-people-read-dashboards
[s-tabfold]: https://bux.osu.edu/blog/accordions-vs-tabs
[s-rto]: https://www.rfc-editor.org/rfc/rfc6298
[s-disclose]: https://www.nngroup.com/articles/progressive-disclosure/
[s-tabs]: https://www.w3.org/WAI/ARIA/apg/patterns/tabs/
[s-eyes]: https://doi.org/10.1109/VL.1996.545307
[s-grafana]: https://grafana.com/docs/grafana/latest/dashboards/build-dashboards/best-practices/
[s-sre]: https://sre.google/sre-book/monitoring-distributed-systems/
[s-nmname]: https://networkmanager.dev/docs/api/latest/nm-settings-nmcli.html
[s-rtl]: https://bugs.launchpad.net/ubuntu/+source/linux/+bug/1365844
[s-nmconn]: https://networkmanager.dev/docs/api/latest/NetworkManager.conf.html
[s-nmpolicy]: https://bugzilla.redhat.com/show_bug.cgi?id=1145646
[s-getdocker]: https://github.com/docker/docker-install/blob/master/install.sh
[s-psi]: https://docs.kernel.org/accounting/psi.html
[s-opus]: https://www.rfc-editor.org/rfc/rfc6716
[s-codecs]: https://www.w3.org/TR/webcodecs/#audiodecoder-interface
[s-psiwho]: https://lkml.iu.edu/2607.0/04766.html
[s-cgroup]: https://docs.kernel.org/admin-guide/cgroup-v2.html
[s-jobs]: https://www.gnu.org/software/bash/manual/html_node/Job-Control-Basics.html
[s-sched]: https://docs.kernel.org/scheduler/sched-stats.html
[s-use]: https://www.brendangregg.com/usemethod.html
[s-fake]: https://github.com/X11Libre/xserver/blob/xlibre-xserver-25.3.0/Xext/present/present_fake.c
[s-hint]: https://www.w3.org/TR/mst-content-hint/
[s-mlme]: https://github.com/torvalds/linux/blob/v6.18/net/mac80211/mlme.c
[s-cubic]: https://www.rfc-editor.org/rfc/rfc9438
[s-quic]: https://www.rfc-editor.org/rfc/rfc9002
[s-red]: https://www.rfc-editor.org/rfc/rfc2198
[s-vaapi]: https://fedoraproject.org/wiki/Hardware_Video_Acceleration
[s-ffhard]: https://fedoraproject.org/wiki/Firefox_Hardware_acceleration
[s-fusion]: https://rpmfusion.org/Howto/Multimedia
[s-render]: https://www.x.org/releases/current/doc/renderproto/renderproto.txt
[s-rtkit]: https://github.com/heftig/rtkit
[s-cups]: https://bugzilla.redhat.com/show_bug.cgi?id=1648697
[s-mosh]: https://mosh.org/
[s-ionice]: https://man7.org/linux/man-pages/man1/ionice.1.html
[s-bbr]: https://www.ietf.org/archive/id/draft-ietf-ccwg-bbr-07.html
[s-aqm]: https://www.rfc-editor.org/rfc/rfc7567
[s-penalty]: https://man.openbsd.org/sshd_config#PerSourcePenalties
[s-eyeballs]: https://www.rfc-editor.org/rfc/rfc8305
[s-icccm]: https://www.x.org/releases/current/doc/xorg-docs/icccm/icccm.html#Peer_to_Peer_Communication_by_Means_of_Selections
[s-clip]: https://developer.mozilla.org/en-US/docs/Web/API/Clipboard_API#security_considerations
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
