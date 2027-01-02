# Changes

Versions are year.month.release.

## Unreleased

## 2027.1.1

- **You can switch to nightly builds of the emulators,** under **This TV → Emulator builds**. Standard, as before, is the set RetroArch's own updater uses. Nightly has libretro's latest, built every night. You can switch back at any time, and the same screen updates the emulators you have when there are newer ones. If a game has save states made with the other set's build, Parlorcade names their slots and asks which build to play with, as they may not load.
- **Uninstalling Parlorcade in the Homebrew Channel now puts RetroArch's settings back within a second or two,** also while RetroArch is open. Before, they stayed changed if the TV restarted in the ten seconds after uninstalling, or before RetroArch was closed, and you had to install Parlorcade again to undo that.
- **The first time you open Emulator builds, it offers to update every emulator from an earlier version.** Those have no record of which build they are. It's your choice: they go on working as they are.
- **If replacing an emulator, BIOS file or picture fails, Parlorcade still knows the old one as its own,** so the next try works and removing Parlorcade can delete it.

## 2027.1.0

- **Parlorcade no longer changes RetroArch's program.** To start games, it used to put a launcher of its own in the program's place, and put it back after every RetroArch update. Now a small script is laid over it for the moment a game is started, and nothing in RetroArch's folder is replaced. RetroArch's own program comes back by itself after the update.
- **RetroArch now keeps the screensaver off itself, as it does without Parlorcade.** That includes paused games: before, the screensaver could start once no controller had been touched for five minutes. On an OLED TV, close the game when you take a longer break. Parlorcade's own screensaver helper, and the permission it needed from webOS, are gone and are removed from your TV by the update.
- **Going to the home screen and back no longer loses the game on webOS 8.** Choosing RetroArch there used to open it again without the game.
- **Joining someone else's game no longer crashes RetroArch** when the TV is signed in to RetroAchievements and the other device isn't. Achievements are off in games you join, and stay on in games you host.
- **RetroArch's online settings are put back right away after an online game that lasted under 30 seconds.** Before, that waited until the next game ended.
- **Uninstalling Parlorcade in the Homebrew Channel puts RetroArch's settings back within seconds,** instead of after two minutes, or once RetroArch is closed if it's open. If the TV restarts before that, RetroArch's settings no longer come back by themselves. Install Parlorcade again and use **Remove Parlorcade**.
- **Setup no longer suggests where emulators, BIOS files and artwork should go.** It used to mark the TV's own storage as suggested whenever they fit there. Now it shows the free space in both places and leaves the choice to you. If they don't fit on the TV but do on the drive, a new setup offers only the drive.

## 2026.12.13

- **Parlorcade's starter is protected again after the TV restarts.** In developer mode, webOS makes the files of every homebrew app writable by all programs on the TV each time it starts. Parlorcade already took that back for its own folder, but not for the small part that starts it.

## 2026.12.12

- **Removing Parlorcade goes on if the app is closed meanwhile,** or if webOS closes it to free memory. Opened again during the removal, it asked to pair the TV and then set itself up again.

## 2026.12.11

- **The background service is looked after again** if webOS ends the part that restarts it, and after installing the same version again. If that doesn't work, **This TV** says why, and it's tried again the next time Parlorcade comes to the screen.
- **Other apps on the TV can't install Parlorcade's service** or switch it back on.
- **webOS 7 and older: Parlorcade says at once that the TV is too old,** instead of when setup fails.

## 2026.12.10

- **Parlorcade's background service is now started through webOS's own service system.** If it stops unexpectedly, it's started again by itself instead of at the next restart of the TV.
- **Clearer when setup fails.** If the Homebrew Channel can't give Parlorcade root, the screen says so and why, instead of showing a command. Long lines on **Report this TV** no longer run off the screen.

## 2026.12.9

- **Saves no longer get stuck after installing Parlorcade again.** If a game was played on another device meanwhile, its save on the TV stopped syncing, and only RetroArch's log said so. Now RomM's newest replaces the TV's if that's an older save of the same game that RomM still has. Otherwise Parlorcade asks which to keep when you start the game. **This TV → Saves that differ** lists the ones still to choose.
- **The wrong save can be put back.** The one you didn't choose stays on the TV. Select it under **This TV → Saves set aside** and choose **Use this one instead**.

## 2026.12.8

- **webOS 8, 9 and 10: Parlorcade starts.** LG leaves parts of Python out of these versions, and Parlorcade needed two of them.
- **webOS 8: USB drives keep working in RetroArch** after one is unplugged or another is added.
- **More of your saves are there before the first game** on a TV where RetroArch has never run. Parlorcade used to stop after fetching one. It now goes on for up to 10 seconds, that game's saves first, and RetroArch fetches the rest while you play.
- **Reinstalling puts emulators, BIOS files and artwork back on the USB drive** if you kept them there. Uninstalling moves them inside the TV, and they used to stay there.
- **Works better next to a boot script that mounts USB drives for apps.** Parlorcade already left such mounts alone, but could leave its own behind when the drive was unplugged or Parlorcade removed.
- **webOS 5, 6 and 7 aren't supported yet.** They were called experimental, but Parlorcade can't run on the Python LG ships there. The installer now says so.
- **The Homebrew Channel describes Parlorcade on its page:** what it does, what it needs and how to remove it. Before, it said there was no description.
- **A game you've barely played here says “Last played today”.** It used to say “Played 0 min, last today”, or just “last today”.

## 2026.12.7

- **The app has a new ID**, `io.github.parlorcade.webos`, to match how webOS Homebrew names apps. A TV sees it as a different app, so 2026.12.6 won't be offered this version. If you installed 2026.12.6, choose **This TV → Remove Parlorcade** first, then install this one. Your saves stay on the TV, and you choose whether your games do.

## 2026.12.6

The first public release. Earlier versions were only used on the maintainer's own TVs.

- **Your RomM library on a rooted LG TV:** browse it with the remote or a controller, install games to the TV or a USB drive, and play them in RetroArch. You can also send games to the TV from RomM.
- **Setup does the rest:** RetroArch, the emulators your systems need, and the BIOS files you keep in RomM.
- **Saves stay in sync with RomM.** Newer ones are fetched before a game starts, and yours are sent when it ends. A save that changed in both places is left alone until you choose. If you pair another account, Parlorcade asks what to do with the saves on the TV first.
- **RetroAchievements, online play and trailers.**
- **Three looks and seven color themes.**
- **Removing it** puts RetroArch back, always keeps your saves, and asks what else should go.

Good to know:

- It's tested on two LG models, both on webOS 11. webOS 5 to 10 is experimental, and nobody has tried it on a TV yet.
- CD-i games may only show a black screen, and some systems are too slow on some TVs. [Tested TVs](https://parlorcade.github.io/parlorcade/tested-tvs.html) has the details.
