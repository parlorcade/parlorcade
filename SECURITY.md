# Security

## Reporting a problem

Please report security problems privately, through **[Report a vulnerability](https://github.com/parlorcade/parlorcade/security/advisories/new)** on GitHub, not in a public issue. Say what you found, how to reproduce it, and which version.

Fixes go into the next release, and the advisory is published once TVs can update.

## How the service protects itself

The service runs as root and listens on `127.0.0.1:8765`, which every app on the TV can reach, the TV's web browser included. So:

- **Only the app can use its API.** Requests to `/app/…` must carry the app's key (`X-Parlorcade-Key`). The service makes the key on first start (`app.key`, root only) and writes it into the app's own folder as `key.js`, which web pages can't read. Other programs installed on the TV can.
- **Only requests addressed to the TV itself are answered** (`127.0.0.1:8765` or `localhost:8765`), so a web page can't reach the service by pointing its own name at the TV (DNS rebinding).
- **The save sync relay needs its own password**, which only RetroArch is given, and only passes RetroArch's sync requests to RomM: paths with `.` or `..` steps, also percent-encoded, are refused. RetroArch keeps that password in its settings file, which other programs installed on the TV can read.
- **The RomM token only goes to the server that gave it.** It isn't sent along with a redirect to another address, and a request that was under way when the TV is switched to another server ends with the first. An address without encryption is only used if you say so in setup, and a certificate the TV doesn't trust is never a reason to go without one.
- **Names from the server are made safe** before they become files: one path step each, no `/`, `.` or `..`, and every file written is checked to land inside its folder.
- **Files outside its own folder are written without root's rights.** RetroArch's folder, the games and the USB drive are open to other programs on the TV. The service takes on RetroArch's user while it writes there, so a link planted in one of those places gets nobody further than RetroArch itself.
- **Limits** on the size of requests, downloads and pictures, on open connections and on how long they may sit idle, since a TV has little memory.
- **RetroArch settings** written by the service can't carry quotes or line breaks into other settings. The script that opens a game is written by the service for that one launch and takes nothing from the app that opens RetroArch, so other apps can't use it to load something else.
- **The service's files** are in `/var/lib/parlorcade`, readable only by root.
- **Some code that runs as root is in the app's own folders,** under `/media/developer/apps`: the starter (`lgservice/`), the installer and the scripts it runs, and the script that runs when the TV starts. webOS only starts a service from there, and it means that uninstalling the app is enough to stop it. As with other homebrew apps, webOS unpacks these folders writable by every user. The installer makes them root's and not writable by others the first time Parlorcade is opened, and stops if it can't. In developer mode, webOS makes them writable by every user again each time the TV starts. The service takes that back when it starts, but until then, for less than a minute on the TV we looked at, another program could change them. The folders that hold all apps are webOS's. On the TVs we looked at, every user can write to them, so a program with access there could still put another folder in the place of Parlorcade's. Parlorcade can't change that.
- **The starter takes no parameters.** Any app on the TV can call it, and can only start the service that came with Parlorcade or ask what TV this is. Installing, which also switches a service back on that was switched off, only works for Parlorcade's own app. webOS says which app is calling.
- **No passwords are kept.** RomM uses device pairing; RetroAchievements keeps only its token.

## Limits

Emulators are native programs. They come from the mirror RetroArch's own updater uses, retroarch-cores.webosbrew.org, or from libretro's build server, buildbot.libretro.com, if you choose nightly builds. Parlorcade doesn't check signatures for them. It only downloads them over HTTPS, so they are as trustworthy as the server they came from. They run in RetroArch's sandbox. The service only loads one to read its name or to see whether it loads, in a separate process without root.

On a rooted TV the Homebrew Channel lets any installed app run commands as root, through its public `exec` API. Parlorcade can't change that; what the above protects against is a web page, or code that can only write files (a misbehaving emulator core, say), getting the service to do something for it.
