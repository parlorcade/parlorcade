![Parlorcade: RomM on your LG TV](docs/brand/social.png)

# Parlorcade

A [RomM](https://github.com/rommapp/romm) client for rooted LG TVs. Pick a game from your own server on the sofa, play it in RetroArch, and your save goes back to RomM.

It started with a question: I had RetroArch on my TV and RomM on my server, so could the two talk to each other? Now they do.

I designed, directed, reviewed and tested it, and Claude, Anthropic's AI, wrote the code. [How it was built](#how-it-was-built) says more.

Parlorcade runs as root on the TV. It has been tested on two models, both on webOS 11.

![Home, in the Shelf look](docs/screenshots/shelf-home.png)

| | |
|---|---|
| ![The library](docs/screenshots/shelf-library.png) | ![A game's page](docs/screenshots/shelf-game.png) |
| ![Home in the Terminal look](docs/screenshots/terminal-home.png) | ![Home in the Console look](docs/screenshots/console-home.png) |

[Watch the 40-second tour](docs/screenshots/tour.mp4). The games shown are free homebrew, [credited here](docs/screenshots/README.md).

## What you get

- **Your RomM library on the TV**, with systems, collections, favorites, search, art and trailers. It works with the remote or a controller.
- **Install and play.** Games go to the TV or a USB drive and open straight in the right emulator. When you quit, you're back in Parlorcade.
- **Send games from RomM.** The TV shows up there as a device, so you can install to it from your phone or computer.
- **Saves that follow you**, through RetroArch's own Cloud Sync.
- **RetroArch set up for you:** RetroArch itself, the emulators your systems need, and the BIOS files you keep in RomM.
- **RetroAchievements**, with your latest unlocks on the home screen.
- **Online play:** host a game, or join one from the libretro lobby or your home network.
- **Three looks and seven color themes.**

## What you need

- **A rooted LG TV with the [Homebrew Channel](https://github.com/webosbrew/webos-homebrew-channel).** See whether yours can be rooted at [CanI.RootMy.TV](https://cani.rootmy.tv). Rooting is at your own risk: LG doesn't support it, and a firmware update can undo it.
- **webOS 11.** That's what it has been tested on. webOS 8 to 10 is experimental: nobody has tried it on a TV yet. webOS 7 and older aren't supported yet, and a TV without an ARM processor won't work.
- **RomM 5.5 or newer**, somewhere the TV can reach, and an account that may add devices.
- **Somewhere to put games.** LG TVs have little storage of their own, so a USB drive helps.

Emulators are set up for [91 systems](docs/tested-tvs.md#systems). A script has run 44 of them on two TVs, and the rest are untried. [Tested TVs](docs/tested-tvs.md) shows how each one ran, including the ones that were too slow.

## Install

Before you start, back up your RetroArch saves and settings if you'd miss them. Setup changes some RetroArch settings, and [asks first](#questions-and-answers).

1. Open the Homebrew Channel on the TV, go to its settings and choose **Add repository**. Type this address:

   ```text
   https://parlorcade.github.io/parlorcade/apps.json
   ```

2. Go back to the list. Parlorcade is at the very end of it, not in alphabetical order. Open it and choose **Install**, then **Launch**.
3. Follow the setup. It asks for your RomM address, has you approve the TV in RomM, and connects RetroArch.

After that, Parlorcade is the last icon in the row of apps on the TV's Home screen.

**To update,** open Parlorcade in the Homebrew Channel and choose **Update**, then open the app once. The Homebrew Channel doesn't announce new versions. To hear about them, watch this repository's releases on GitHub.

**Still on 2026.12.6?** The app's ID changed after it, so that version isn't offered updates. Choose **This TV → Remove Parlorcade**, then install it again as above. Your saves stay on the TV, and you choose whether your games do.

To remove it, use **This TV → Remove Parlorcade** and not just the Homebrew Channel. That way you choose what goes with it, and RetroArch is put back while you watch.

If something doesn't work, start with [Troubleshooting](docs/troubleshooting.md). Whether it works or not, **This TV → Report this TV** helps me fill in the list of TVs.

## Questions and answers

**Where do games and BIOS files come from?**
From your own RomM server, and nowhere else. Parlorcade includes no games or BIOS files. It plays what's in your library, the way a Plex or Jellyfin app does.

**Why does it need root?**
webOS keeps apps out of each other's files. Parlorcade has to put games, emulators and settings where RetroArch can use them, show it the games on your USB drive, and keep running in the background.

**What does it change in RetroArch?**
Its settings: Parlorcade turns on Cloud Sync with your RomM, and changes how a game is closed and how the menu opens. This happens when you choose **Connect RetroArch** in setup, and not before. Your own settings are kept, and RetroArch gets them back when you remove Parlorcade. If you keep emulators, BIOS files or artwork on a USB drive, their folders in RetroArch become links to it. RetroArch's program is never changed. [How it works](docs/how-it-works.md#playing) explains how games are started.

**How is the background service protected?**
It only listens on the TV itself, needs a key that web pages can't read, and refuses requests addressed to any other name. [Security](SECURITY.md) has the details and the limits.

**How does it sign in to RomM?**
You approve the TV in RomM, and the TV gets a token you can take back there. Parlorcade never asks for your password. RetroArch's sync can only sign in with one, so saves go through the service, which uses the token instead.

**How are existing files protected?**
Parlorcade keeps a list of the files it puts on the TV, and checks a file's contents before it deletes or replaces it. Games and BIOS files you added yourself aren't on that list, so they stay as they are. If you replace one of its files with your own, that one is yours too.

**What information leaves the TV?**
The TV talks to your RomM server and the services you choose to use. The project runs no accounts, analytics or telemetry. [Privacy](docs/privacy.md) lists everything the TV connects to.

**How do I uninstall it?**
Use **This TV → Remove Parlorcade**. It asks whether the games, BIOS files and emulators it added should go too, and always keeps your saves. Uninstalling from the Homebrew Channel also puts RetroArch back, but [leaves more behind](docs/how-it-works.md#removing-it).

## How it was built

It began as a way to use my own RomM library on my own TV, and I kept going. I use my tools to build new tools: I decide what it should do and how it should look and feel, Claude writes the code, and I review it and use it on my TVs. I answer for what's in here.

- **On every change**, automated tests check the service, and install and remove Parlorcade on a stand-in TV: a container with a pretend RomM, RetroArch and USB drive. They cover updates, power cuts, a full TV and restarts.
- **On real TVs**, a script plays one game per system and records the speed and a picture. Uninstalling was tried with and without a restart, and with the USB drive gone. [Tested TVs](docs/tested-tvs.md) has the results, including what doesn't run well.
- **Problems found in review** are reproduced with a failing test before they're fixed, wherever that can be done.

[Contributing](CONTRIBUTING.md) explains how to run the tests yourself.

## Read more

[Website](https://parlorcade.github.io/parlorcade/) · [How it works](docs/how-it-works.md) · [Troubleshooting](docs/troubleshooting.md) · [Tested TVs](docs/tested-tvs.md) · [Privacy](docs/privacy.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md)

## Thanks

- [RomM](https://github.com/rommapp/romm), the library this brings to the TV
- [RetroArch and libretro](https://www.retroarch.com), and the authors of every emulator, who do the actual playing
- [webOS Homebrew](https://www.webosbrew.org), for the Homebrew Channel and for RetroArch on LG TVs
- [RetroAchievements](https://retroachievements.org), and the people who write the achievements

Parlorcade is unofficial. It isn't made by, affiliated with or endorsed by any of them, or by LG.

## License

GNU General Public License, version 3 or later ([LICENSE](LICENSE)). The fonts and the QR code generator have their own licenses, listed in [NOTICE.md](NOTICE.md).
