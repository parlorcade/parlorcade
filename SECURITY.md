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
- **RetroArch settings** written by the service can't carry quotes or line breaks into other settings. The launch wrapper only loads emulators by name from RetroArch's own emulator folder, and only the service's own netplay settings file.
- **Files:** the service lives in `/var/lib/parlorcade`, readable only by root, not under `/media/developer`, which every user on the TV can write to. The installed app's folder is root's and not writable by other users. The one exception is the short script that starts the service with the TV: it's a link into the app's folder, as webOS Homebrew asks, so that uninstalling the app is enough to stop it. The folder that holds all apps is writable by every user on the TV, so code that can write there could put another script in its place.
- **No passwords are kept.** RomM uses device pairing; RetroAchievements keeps only its token.

## Limits

Emulators are native programs, and the mirror RetroArch's own updater uses, retroarch-cores.webosbrew.org, publishes no signatures for them. Parlorcade only downloads them over HTTPS, so they are as trustworthy as that server. They run in RetroArch's sandbox. The service only loads one to read its name, in a separate process without root.

On a rooted TV the Homebrew Channel lets any installed app run commands as root, through its public `exec` API. Parlorcade can't change that; what the above protects against is a web page, or code that can only write files (a misbehaving emulator core, say), getting the service to do something for it.
