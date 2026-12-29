# Contributing

Thanks for helping. Bug reports and ideas go in [Issues](https://github.com/parlorcade/parlorcade/issues); security problems go through [SECURITY.md](SECURITY.md) instead.

## Sending a change

For anything bigger than a small fix, open an issue first, so you don't spend an evening on something that won't fit.

1. **Branch** from `main`: `fix/…`, `feature/…` or `docs/…`. `main` is the only permanent branch, and it should always be ready to release.
2. **Keep it to one subject.** Two fixes are two pull requests.
3. **Run `tools/check.sh`**, and try the change on a TV if you can.
4. **Add a line to `CHANGELOG.md`** under "Unreleased" if people would notice the change. Write it for them, not for developers.
5. **Open a pull request.** The template asks what changed, how you tested it, and whether AI helped.

Every change to `main` goes through a pull request, the maintainer's too. It's merged as one commit once the checks pass and the maintainer has reviewed it.

**The title** becomes that commit's first line, and the description, tidied up, becomes the rest. Start with the part it touches, then say what's different, in plain words:

- `Online: line the page up with the header`
- `Screensaver: let it start after five minutes without a button`
- `Docs: say which BIOS names the CD32 needs`

**AI is welcome here**, since most of this was written with it. Say that you used it, read what it wrote, and be ready to explain why the code is the way it is. Changes nobody has read will be closed.

## The layout

| Folder | What |
| --- | --- |
| `app/` | The TV app: `index.html`, fonts and icons, the code in `js/` and the styles in `css/`, both by subject (below). `old.js` loads `old.css` on older TVs only (webOS 22 and older); `tools/check-old-css.py` fails when a file in `css/` uses something `old.css` should cover. |
| `service/` | The service: `parlorcade.py` starts it, and `parts/` holds the code by subject (below). Also its installer, uninstaller, boot hook, `run.sh` (what the starter runs) and RetroArch launch wrapper, and `systest.py`, which tries every system on a TV. |
| `lgservice/` | The starter: a small service on webOS's own bus that installs, starts and looks after the one in `service/`. JavaScript that webOS 8's Node.js can run. |
| `tools/` | `build.sh` (the package), `check.sh` (every check CI runs), `make-icons.py` (the app's icons), `make-brand.py` (`docs/brand/`: avatar and social preview), `test-systems.sh` (tries every system on a TV), `build-site.py` (the website), `check-release.sh` (is this tag fit to release?), `demo/` (the demo server the screenshots come from). |
| `tests/` | The service's unit tests, the starter's (`lgservice.js`), and two tests on a stand-in TV in a container (`removal-tv.sh`, `systest-tv.sh`). |
| `docs/` | Troubleshooting, tested TVs, how it works, privacy. These are also pages of the website. |
| `site/` | The website's front page and style. `tools/build-site.py OUT_FOLDER` puts the site together. |

### The app's parts

| File in `app/js/` | What |
| --- | --- |
| `core.js` | Calls to the service, and small helpers every other file uses |
| `main.js` | Starting up, coming back from a game, games that didn't start. Loaded last. |
| `remote.js`, `gamepad.js` | Moving the focus with the remote or a gamepad, and Back; a gamepad's shortcuts |
| `menu.js`, `home.js`, `library.js`, `select.js` | The menu, Home, lists of games, and picking several at once |
| `game.js`, `achievements.js`, `online.js` | A game's page, its achievements, playing online |
| `service.js`, `setup.js`, `pair.js`, `looks.js` | Getting the service running, setup and This TV, pairing, looks and colors |
| `saves.js` | Whose saves are on the TV, and the ones set aside |
| `report.js`, `remove.js` | Report this TV, and Remove Parlorcade |

They're plain scripts without a bundler, loaded one after another by `index.html`, and share one set of names. A new file has to be added there. What a file runs while it loads may only use the files before it; inside a function everything is there.

### The app's styles

| File in `app/css/` | What |
| --- | --- |
| `colors.css` | The color themes |
| `base.css` | What every screen shares: the page, buttons, text boxes, messages |
| `menu.css`, `home.css`, `library.css`, `game.css`, `setup.css` | One part of the app each. Covers are in `library.css`, and pairing and This TV in `setup.css`. |
| `shelf.css`, `console.css` | What those two looks change. Terminal is the look without either. |
| `focus.css` | How the thing you're on stands out |

`index.html` loads them in this order, and it counts: the looks change what comes before them. A long rule has up to three groups of lines: position and size, then type, then colors and borders.

### The service's parts

| File in `service/parts/` | What |
| --- | --- |
| `main.py` | The main loop, and the commands for a terminal |
| `common.py` | Paths, settings, the log, secrets, safe names, requests to RomM. Uses none of the others. |
| `server.py` | The RomM server's address, and pairing |
| `drives.py` | USB drives, making them visible to RetroArch, moving emulators and BIOS files |
| `installs.py`, `art.py`, `firmware.py`, `emulators.py` | Games and playlists, cover art, BIOS files, and which emulator plays what |
| `retroarch.py` | RetroArch's installation, settings and launcher |
| `playing.py` | Starting games, why one didn't start, what's being played, play time, trailers |
| `achievements.py`, `netplay.py`, `screensaver.py` | One each |
| `appapi.py`, `setup.py` | What the TV app can ask for; setup, This TV and the report |
| `relay.py` | The HTTP server: the app's requests, and Cloud Sync passed on to RomM |
| `leftout.py` | Stand-ins for two Python modules that webOS 8 lacks and `relay.py` needs |
| `saves.py` | Sending new saves to RomM when RetroArch has closed |
| `aside.py` | Whose saves are on the TV, and the ones set aside for other accounts |
| `removal.py` | Remove Parlorcade |

They call each other by file name (`drives.storage_root()`), never `from … import a_function`. That keeps it clear where things live, and lets a test replace one in one place. A unit test checks that every such call exists.

## Rules of the house

- **The app is ES5.** It runs in the TV's own browser engine, which on older TVs is old: `var`, `function`, no arrow functions, classes, `let`/`const` or template strings. Every top-level name must be declared once (`tools/check-app.js` refuses a build otherwise).
- **The service is standard-library Python**, nothing to install: TVs have Python 3 but no pip. CI runs the tests on the versions LG ships: 3.8 (webOS 8), 3.10 (webOS 9 and 10) and 3.12 (webOS 11). LG also leaves modules out; `LeftOut` in `tests/test_service.py` lists the ones found so far.
- **Scripts are POSIX `sh`** (BusyBox on the TV), not bash.
- **Anything from the server is untrusted:** names go through `safe_name`, paths through `inside`, RetroArch settings through `cfg_value`, downloads through `save_to`.
- **Outside `/var/lib/parlorcade`, write as RetroArch, not root:** inside `with common.as_retroarch():`. Other programs can write to those folders too.
- **Never delete or replace what Parlorcade didn't put there.** `installed.json` and `added.json` say what it did.
- **The TV comes first:** never block its boot, never fill its internal storage, and leave RetroArch's settings as they were when it's open (it rewrites them on exit).

## Checks

```sh
tools/check.sh
```

This compiles the service, checks the shell scripts and the app's code, and runs the unit tests. CI runs the same on every pull request.

Changing how Parlorcade installs, removes itself or touches RetroArch's files? Also run `tests/removal-tv.sh`. It installs and removes the real service on a stand-in TV in a container, and needs Docker on an ARM computer.

## Testing every system on a TV

```sh
tools/test-systems.sh <ssh host> --list      # what would be tested
tools/test-systems.sh <ssh host>             # one game per system, 30 seconds each
tools/test-systems.sh <ssh host> n64 --secs 60
tools/test-systems.sh <ssh host> --play --secs 60     # and press buttons
tools/test-systems.sh <ssh host> nes --steps start-w3-select-start-a-right2
```

This starts an installed game of each system and records whether it starts, whether it runs at full speed and whether it shows a picture. It also counts how often the screen really refreshes. It takes over the TV; any button on a remote or gamepad stops it. Games run muted, and saves, play time, achievements, Cloud Sync and RetroArch's own files stay as they were. Results land in `test-results/`, which git ignores because the pictures show your games.

`--play` makes a pretend gamepad (with the kernel's `uinput`, so nothing is opened to the network), presses its way through the menus, moves about, and saves five pictures on the way. Look at them before calling a system played: many games stop at a name to type or a long intro. `--steps` gives one game the buttons its menus need first; `w3` waits three seconds.

A pass means "starts and runs at full speed", without `--play` for half a minute of mostly title screens. It doesn't say how a system plays: sound, controls and busy scenes need a person. Changing the test itself? Run `tests/systest-tv.sh` (needs Docker).

## Trying the app on a computer

The app can run in a desktop browser at 1920×1080 against a service, either one on a TV or one on your computer.

**Against a TV**, through an SSH tunnel (the service only answers on the TV's loopback):

```sh
ssh -N -L 18765:127.0.0.1:8765 root@<tv>
```

Then, in a copy of `app/`, add a `version.js` that says `window.PARLORCADE_BUILD = {"version": "dev", "port": 18765, "preview": false, "appId": "io.github.parlorcade.webos"};`, copy the TV's `key.js` from the installed app's folder next to it, and serve the folder on `127.0.0.1` (for example `python3 -m http.server -b 127.0.0.1 8790`).

**On your computer**, with a preview service that only answers the app (no claiming, no downloads, no RetroArch changes):

```sh
PARLORCADE_HOME=/tmp/pc PARLORCADE_APP_DIR=/path/to/app-copy PARLORCADE_PREVIEW=1 \
  PARLORCADE_RELAY_PORT=18798 python3 service/parlorcade.py serve
```

It writes `key.js` into `PARLORCADE_APP_DIR` itself. Setup screens that need the TV (drives, RetroArch) show errors here; that's expected.

## Building and installing on a TV

You need `ares-package` from the [webOS CLI](https://www.npmjs.com/package/@webos-tools/cli) (`npm install -g @webos-tools/cli@3.2.6`).

```sh
tools/build.sh                 # dist/io.github.parlorcade.webos_<version>_all.ipk
PREVIEW=1 tools/build.sh       # io.github.parlorcade.webos.preview: installs next to the real app
```

`PREVIEW=1` is for working on the app's screens. It pairs with RomM as a device of its own, "(preview)", and never installs games or touches RetroArch. It has nothing to do with a **pre-release** on GitHub (below), which is the real app, complete, waiting to be tried.

Copy the package to the TV's `/tmp` and install it as root over SSH:

```sh
luna-send -n 30 -w 90000 luna://com.webos.appInstallService/dev/install \
  '{"id":"io.github.parlorcade.webos","ipkUrl":"/tmp/io.github.parlorcade.webos_<version>_all.ipk","subscribe":true}' </dev/null
```

then open the app: it installs or updates the service itself.

## Releases

Versions are year.month.release: `2026.12.0`, `2026.12.1`, then `2027.1.0`. There's no schedule. A release goes out when there's something worth having, and a security fix goes out on its own right away.

1. **Prepare.** In a pull request called `Release 2026.12.1`, rename "Unreleased" in `CHANGELOG.md` to `## 2026.12.1`, tidy the lines, and put an empty `## Unreleased` above it. Put the new version in `app/appinfo.json` and `tools/demo/tv.py`, and take `docs/screenshots/shelf-tv.png` again, which shows it.
2. **Tag** the merged commit:

   ```sh
   git switch main && git pull && git tag v2026.12.1 && git push origin v2026.12.1
   ```

   The Release workflow checks the tag (`tools/check-release.sh`), runs the tests, builds the package and publishes it as a **pre-release**. TVs aren't offered pre-releases.
3. **Try it on a TV.** Install that package over the previous version, open Parlorcade, play a game, quit, and check that the save reached RomM.
4. **Promote** the same files:

   ```sh
   gh release edit v2026.12.1 --prerelease=false --latest
   ```

   The website then updates, and the Homebrew Channel has it for TVs.

If step 3 finds a problem, fix it on `main` and release the next number. A tag is never moved, and a number is never used twice.

To fix an older version when `main` isn't ready, branch from its tag (`release/2026.12`), bring the fix over from `main`, and tag there. That should be rare.

## License

By contributing you agree that your work is released under the project's license, GPL-3.0-or-later. Add the license header (`SPDX-License-Identifier: GPL-3.0-or-later`) to new source files.
