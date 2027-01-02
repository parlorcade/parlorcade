# How Parlorcade works

Parlorcade has three parts, shipped in one Homebrew Channel package:

- **The TV app** (`app/`): a webOS web app, the screens you use. It holds no credentials; it only talks to the service on the TV's own loopback address.
- **The service** (`service/parlorcade.py` and `service/parts/`): a Python program (standard library only, as webOS has Python 3 but no pip) that runs as root in the background. It holds the RomM device token, downloads games, writes RetroArch's playlists and settings, and answers the app on `127.0.0.1:8765`.
- **The starter** (`lgservice/`): a small JavaScript service on webOS's own service bus, `io.github.parlorcade.webos.service`. It installs the Python service, starts it, and starts it again if it stops unexpectedly.

The first time the app opens, it asks the Homebrew Channel to give the starter root, which is the only command it has it run. The starter then runs `service/install.sh`, which copies the service to `/var/lib/parlorcade` and adds a boot script. Any app on the TV can call the starter, so it takes no parameters: it can start the service that came with Parlorcade, say what TV this is, and nothing else. Installing works too, but only for Parlorcade's own app.

The boot script is a link, `/var/lib/webosbrew/init.d/60-parlorcade`, to a file in the app's own folder, so once the app is gone nothing starts any more. It gives the starter root, as updating the app takes that away, and asks it to start the service. What it did at the last start is in `/var/lib/webosbrew/parlorcade-boot.log`. When the package is updated, the app notices the service is older and has it installed again.

## Where things are

| What | Where |
| --- | --- |
| The service, its settings, pairing and keys | `/var/lib/parlorcade/` (root only) |
| Its log | `/var/lib/parlorcade/service.log` (kept to about 1 MB) |
| Games kept inside the TV | `/media/developer/parlorcade/roms/<system>/` |
| Games on a USB drive | `parlorcade/roms/<system>/` on the drive |
| Emulators, BIOS and cover art, if moved to the drive | `parlorcade/cores/`, `parlorcade/system/` and `parlorcade/thumbnails/` on the drive |
| Playlists, cover art, emulators, BIOS, saves | RetroArch's own folder, `.config/retroarch/` |

A USB drive is found by its filesystem id, not its mount point, because webOS mounts drives at `/tmp/usb/sdX/sdXN` in plug order. If the drive isn't plugged in, the service doesn't take install requests, so they wait in RomM rather than fail or fill the TV.

webOS runs RetroArch in a sandbox (a "jail") with a `/tmp` of its own. On the two TVs tried, both on webOS 11, a USB drive's folder shows up there but is empty, for RetroArch and for other apps. webOS has a rule that would add USB drives (`mountusbdir` in `/etc/jail_native_devmode.conf`), but it's switched off there. Other webOS versions may differ.

So the service bind-mounts the drive's `parlorcade` folder into the jail at the same path. It doesn't share what else is on the drive. If the drive is there already, because of webOS or a boot script of yours, the service leaves it as it is, even if that's the whole drive. When Parlorcade is removed, only its own mounts go.

## Pairing and installs

The TV pairs with RomM as a device (RomM 5.5's device pairing): the app shows a code, you approve it in RomM, and the service keeps the device token. It never sees your RomM password.

Every 15 seconds the service claims pending install requests for the TV, which also keeps the TV "online" in RomM so it's offered as an install target. For each game it downloads RomM's files, keeping RomM's layout (a CD game gets its own folder), and puts them in place once all of them have arrived whole. It adds the game to the system's RetroArch playlist with cover art and a screenshot, and copies that system's BIOS files from RomM. If the system's emulator isn't on the TV yet, because it was left out in setup or the system is new on your server, that is downloaded too. It checks for new BIOS files again each time a game starts.

Files of your own stay yours. If a game's file is already there, it's used but never deleted; if a different file has its name, the install stops and says so. Which of the two it is goes by the contents: the file's checksum in RomM or, where RomM has none that fits, a download to compare it with. A BIOS file you put on the TV yourself isn't replaced by RomM's. Parlorcade keeps the size and checksum of each file it installs, artwork included, and compares the contents before it deletes or replaces one. A file that has changed since counts as yours and stays, such as a game you replaced with another version or an emulator you updated in RetroArch.

Removing a game in Parlorcade deletes the files it installed for that game, and the art it added. Saves are kept. RetroArch's own **Remove** only takes a game off its playlist: the files stay, and Parlorcade lists the game again, as it does when a playlist is damaged or made anew.

You can change where new games go. The ones already installed stay where they are and still open, from a USB drive as long as it's plugged in.

If the TV is deleted in RomM, the app says it was signed out and offers a new code. Games and saves stay. Switching to another RomM server keeps the first one's pairing and list aside for when you switch back.

RetroArch has one set of saves. If you pair the TV with another account, on the same server or a new one, Parlorcade asks what to do with the ones on it, and nothing syncs until you answer:

- **Start fresh** sets them aside on the TV, in `parlorcade-saves` in RetroArch's folder. They come back when that account is paired again and you start fresh then too. It's a move, so it takes no extra room, and one that's interrupted is finished the next time the TV is on. The TV's RetroAchievements sign-in and RetroArch's record of the last sync go and come back with them, so a save that got newer in RomM meanwhile is simply downloaded.
- **Keep them here** leaves them and the RetroAchievements sign-in in use, and sends the new account the saves it doesn't have. The record of the last sync is cleared, so a different save in RomM doesn't replace the TV's unless RomM still has that one too. Otherwise the app asks which to keep.

If there are no saves to ask about, it's a fresh start. The record is also cleared when you connect a RetroArch that synced with somewhere else before. While a move is unfinished or the question is open, nothing syncs and Parlorcade starts no games. If the note of whose saves these are (`saves.json`) is damaged, it asks instead of guessing. Pairing again with the same account asks nothing and keeps the record. Play time that hasn't reached RomM yet waits for the account it was played under.

**This TV → Saves set aside** shows each set and what it takes up, and deletes one, several or all of them. A save you replaced can be put back in use there: it goes to RomM first, then into RetroArch's folder, and the one it replaces is set aside. If that's cut off halfway, the usual sync finishes it. Only the account it was replaced under can use it.

### Where emulators come from

**This TV → Emulator builds** has two sets, from two different places:

| | Standard | Nightly |
|---|---|---|
| From | [webosbrew](https://www.webosbrew.org)'s mirror, `retroarch-cores.webosbrew.org` | [libretro's build server](https://buildbot.libretro.com/nightly/webos/armv7a/latest/), `buildbot.libretro.com` |
| What it is | Copies of libretro's builds, taken now and then | Last night's builds |
| RetroArch's own updater uses it | Yes | No |

Both only have the latest build of each emulator, so Parlorcade can't go back to a particular older one. Choosing a set replaces the emulators Parlorcade installed, and new ones come from it too. Nothing updates by itself: the screen shows an **Update** button when there are newer builds. It shows one for emulators from before 2027.1.1 too, as there's no record of which build they are. Before an emulator is replaced, the service checks that the new one loads on this TV, and otherwise keeps the old one. It can't tell whether games run well in it.

**Updating emulators inside RetroArch always gets webosbrew's,** whatever you chose in Parlorcade. An emulator updated that way isn't Parlorcade's any more, so switching sets leaves it alone. To have Parlorcade manage it again, delete it in RetroArch and install a game for it.

In-game saves work in both. Online play needs the same build on both devices.

**Save states** are copies of an emulator's memory, so one made with a build from one set may not load in the other's. The file doesn't say which build made it. So when an emulator is replaced by a different one from the other set, the service notes which set its states on this TV are from (`state-builds.json`). If a game has a state from the other set in any slot, Parlorcade names those slots before starting it and asks: go back to the other build of that one emulator, or play with the one that's there. It asks once for each state. To move on to the new build without losing your place, go back, load the state, save inside the game, and update the emulator under **Emulator builds**.

It only tells the two sets apart, not newer and older builds within one. It can't tell for states that were made on another device, and doesn't ask about those.

## Playing

**Play** starts RetroArch on the game with the right core. webOS can open RetroArch, but RetroArch on webOS ignores which game it's asked to open. So for that one launch, the service lays a small script over RetroArch's program: a bind mount inside RetroArch's sandbox, so nothing in RetroArch's own folder changes. webOS opens RetroArch the usual way and starts the script instead. The service takes the mount away at once, and the script then runs RetroArch's own program with the core and the game. A restart of the TV clears the mount, and so does the service when it starts, if a launch was ever cut off halfway. The code is in `service/parts/launching.py`.

Opening RetroArch from the TV's home screen starts it as always. Up to 2026.12.13 Parlorcade replaced RetroArch's program with a launcher of its own and kept the real one as `retroarch.bin`. Newer versions put it back by themselves once RetroArch is closed.

When RetroArch closes after a Play, the service reopens Parlorcade, unless something else is on screen by then. Parlorcade also sets RetroArch so **Close Content** quits straight back, and so **Select + Start** on a controller opens RetroArch's menu during a game.

## Save sync

RetroArch's Cloud Sync speaks WebDAV, and RomM 5.5 offers a WebDAV endpoint for it (`/api/sync/retroarch`). RetroArch can only sign in with a username and password, so instead of storing your RomM password, RetroArch signs in to a relay inside the service, which forwards only those sync requests to RomM with the device token. Saves and save states sync; RetroArch's settings don't.

RetroArch syncs when it starts, but a game started from Parlorcade has loaded its save by then. So before starting one, the service fetches the saves that are newer in RomM, for up to 10 seconds; if RomM can't be reached, the game starts with the save on the TV. RetroArch doesn't sync when it quits either, so once it has closed, the service sends the saves that changed on the TV, by RetroArch's own rules. If a save changed in RomM too since the last sync, or there's no record of one, RetroArch leaves both alone, and the service settles it:

- **RomM keeps a game's older saves.** If the TV's is one of them, the newest from RomM replaces it before the next game. It has to have the same contents and be listed in RomM for the same game and emulator, with an earlier date. A new, empty save looks the same in many games, so contents alone aren't enough.
- **Otherwise the app asks** when you start the game, also if it isn't certain which game RomM's save belongs to. That goes for save states too, as RomM keeps only the latest. The one you don't choose is kept in `parlorcade-saves` in RetroArch's folder.

## RetroAchievements

You sign in once in the app. The service keeps only the token RetroAchievements returns, never your password, and gives it to RetroArch.

RetroArch announces an achievement while you play. When the game ends, the service reads the new ones from RetroArch's log, and Parlorcade shows them right away. Everything else about achievements comes from RomM, which asks RetroAchievements for your progress on its own schedule. Once RomM has an unlock too, its record (with the exact time) replaces the TV's.

## Netplay

The Online screen lists games being hosted in the libretro lobby that are also in your RomM library (the same file, by checksum), whether or not they're on the TV yet, and can host or join. The service writes the netplay settings for that one game and RetroArch does the rest.

Achievements are off while the TV has joined someone else's game, and back on afterward. RetroArch 1.22.2 can crash when its own game state includes achievements and the host's doesn't match it. Games the TV hosts keep them.

Hosting has three choices. A private room (with a code) and an open room go through libretro's relay and are listed in the lobby, so no router setup is needed. **Home network** hosts on the TV itself, for devices in the house: they find it with RetroArch's LAN search or join by the TV's address. Handhelds whose RetroArch has no lobby list need this. The other way round, **Join by address** joins a game another device hosts (from RetroArch's own Netplay menu) by its address.

Opening Online also searches the home network: the service broadcasts RetroArch's own LAN query (UDP 55435), and every RetroArch hosting there answers with its game, checksum and core. Join by address is there for hosts that don't answer.

Both players need the same ROM file (RetroArch compares checksums) and the same core. Joining a game that's already running copies the host's state to the new player; if their core is a different build, that copy fails and their screen keeps showing their own game while their buttons still work on the host. Choosing Restart on the host starts both from power-on, in step.

Handheld systems with their own network play menu (muOS's Network Play, for one) add a pairing step plain RetroArch doesn't speak. Join from RetroArch's own Netplay menu instead.

## Screensaver

The TV starts its screensaver when the remote hasn't been used for a while, and doesn't count gamepad buttons pressed in a RetroArch game. webOS asks running apps first, though, and RetroArch says no for as long as it's open. Parlorcade does nothing here.

RetroArch 1.22.2 also says no while a game is paused, and when it's left open behind another app. A paused game therefore stays on screen until you close it or the TV turns itself off. On an OLED TV, close the game or turn the TV off when you take a longer break.

## Home Assistant

The service can tell Home Assistant what's being played. It's off until you set it up, on both sides.

**1. In Home Assistant**, add a sensor that listens on a webhook. This goes in `configuration.yaml`; if there's already a `template:` section, add the part below that line to it. Replace the webhook id with a long random one of your own: anyone on your network who knows it can post to it.

```yaml
template:
  - triggers:
      - trigger: webhook
        webhook_id: replace-with-a-long-random-id
        allowed_methods: [POST]
        local_only: true
    sensor:
      - name: Living Room TV game
        unique_id: living_room_tv_game
        icon: mdi:gamepad-variant
        state: "{{ trigger.json.title[:255] if trigger.json.playing else 'Nothing' }}"
        picture: "{{ trigger.json.cover | default('', true) }}"
        attributes:
          platform: "{{ trigger.json.platform | default('', true) }}"
          started_at: "{{ trigger.json.started_at | default('', true) }}"
```

Restart Home Assistant. The sensor stays "Unknown" until the TV first posts to it.

**2. On the TV**, as root, save the webhook's address, with your Home Assistant's address in it:

```sh
echo 'http://192.168.1.10:8123/api/webhook/replace-with-a-long-random-id' > /var/lib/parlorcade/ha-webhook.url
chmod 600 /var/lib/parlorcade/ha-webhook.url
```

The sensor changes within a few seconds, with no restart on the TV. Give each TV its own sensor and webhook id. If nothing arrives, look for `home assistant:` in the service's log. Remove Parlorcade deletes this file.

The service posts JSON when a game starts and stops, and repeats it every five minutes so Home Assistant catches up after a restart. While a game runs:

```json
{"playing": true, "rom_id": 12, "title": "Game", "platform": "Game Boy Advance", "cover": "https://romm.example/…", "started_at": "2026-12-22T19:04:36Z"}
```

`cover` is an address on your RomM server, or `null`. With no game running it posts `{"playing": false}`.

## Removing it

**This TV → Remove Parlorcade** is the way to do it. It asks whether to also delete:

- the games Parlorcade installed, with their cover art and playlist entries
- the BIOS files it copied from RomM
- the emulators it downloaded

Nothing is ticked to begin with. A BIOS file or emulator that RetroArch already had isn't offered, because the service keeps a list of the ones it added (`added.json`). Saves are always kept.

Whatever you choose, the service stops and no longer starts with the TV, the TV is removed from the devices of every RomM server it was paired with and signed out of RetroAchievements, and RetroArch gets its settings back. A setting you've changed yourself since then stays as you set it. If you never chose **Connect RetroArch**, there's nothing to put back, and RetroArch isn't touched. The last button uninstalls the app; its icon can take a few moments to disappear from the launcher.

Games you keep on a USB drive stay there, but RetroArch most likely can't open them any more: on the TVs tried, webOS doesn't let it see what's on a USB drive, and Parlorcade was what made its folder there visible. Games kept inside the TV still open from RetroArch.

Emulators, BIOS files and artwork kept on the drive are moved back inside the TV. If they don't fit, or the drive isn't plugged in, they stay on the drive and RetroArch starts with none; it can download emulators again itself.

**Uninstalling the app in the Homebrew Channel** without doing that first works too, but webOS gives an app no chance to ask anything. The service puts RetroArch's settings back within a second or two of the app going away. (webOS ends the starter at once, but the service runs apart from it.) If that was only an update, it sets them again. Once the app has been gone for ten seconds, it does the rest and stops for good. Games, BIOS files, emulators and settings stay, and a reinstall picks up where you left off. Emulators, BIOS files and artwork you kept on a USB drive are moved inside the TV if they fit, because RetroArch can't reach them there any more, and a reinstall moves them back to the drive. Moving them can take a few minutes. If RetroArch is open, the rest waits until it's closed. RetroArch writes its settings again when it closes, so they're put back once more then.

If the TV restarts before the rest is done, nothing of Parlorcade's runs any more, but RetroArch already has its own settings back. Only emulators, BIOS files and artwork you kept on a USB drive are a problem then: RetroArch can't reach them, or download others in their place. To put those back, install Parlorcade again and use **This TV → Remove Parlorcade**.

To have RetroArch put back at once, run this as root before uninstalling:

```sh
sh /media/developer/apps/usr/palm/applications/io.github.parlorcade.webos/service/uninstall.sh
```

What stays behind does nothing by itself: `/var/lib/parlorcade`, which only root can read and which still holds the TV's sign-in to RomM, and, after such a restart, up to three small files with `parlorcade` in their names under `/var/luna-service2-dev` (permissions for the starter), the broken link `/var/lib/webosbrew/init.d/60-parlorcade` and the log `/var/lib/webosbrew/parlorcade-boot.log`. To sign the TV out, delete it from your devices in RomM. These can be deleted by hand, as can `/media/developer/parlorcade` and `parlorcade` on the drive, which hold games.
