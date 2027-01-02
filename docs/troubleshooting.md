# Troubleshooting

Start with **This TV** in Parlorcade. It shows whether the TV is paired, whether the games drive is plugged in, and whether RetroArch and its emulators are in place. Anything wrong is in a warning color.

If something was working and stopped, turn the TV off at the wall for ten seconds and on again. That restarts Parlorcade's background service along with the TV; the remote's power button may only put the TV to sleep.

## Installing

### The Homebrew Channel doesn't list Parlorcade

Look at the very end of the list: apps from an added repository come last, not in alphabetical order.

Not there? Check the address under **Repositories** in the Homebrew Channel's settings, letter by letter:

```text
https://parlorcade.github.io/parlorcade/apps.json
```

Then leave the list and open it again. The TV needs internet access for this.

### Updating Parlorcade

Open Parlorcade in the Homebrew Channel and choose **Update**, then open the app once: that updates its background service too. The Homebrew Channel doesn't announce new versions. This TV shows which one you have.

**2026.12.6 isn't offered updates,** because the app's ID changed after it. Choose **This TV → Remove Parlorcade**, then install it again from the Homebrew Channel. Your saves stay on the TV, and you choose whether your games do.

### "Parlorcade couldn't set itself up"

The line under the title says what stopped it.

| It says | What to do |
| --- | --- |
| needs root (Homebrew Channel) | Open the Homebrew Channel's settings: root status should say ok. A TV can lose root after a firmware update, and then has to be rooted again. |
| this TV's processor isn't ARM, or can't run 32-bit ARM programs | RetroArch for webOS can't run on this TV, so Parlorcade can't either. |
| this TV's webOS is too old | Parlorcade needs webOS 8 (also called webOS 23) or newer. |
| service didn't start | Choose **Try again**, then restart the TV. If it's the same, please report it. |

**Report this TV** on that screen makes a filled-in report to scan with your phone. Those reports are how we learn which TVs work.

## Connecting to RomM

### "Couldn't reach" your server

- Open the same address in the TV's own web browser. If that fails too, the problem is between the TV and the server.
- On your home network, use the server's address with its port, like `192.168.1.20:8080`. Names that only your computer knows won't work on the TV.
- `localhost` means the TV itself, so it never works here.

### "The TV doesn't trust" the certificate

The TV only accepts certificates from a public authority, such as Let's Encrypt. A self-signed one is refused. On your home network you can type the address with `http://` instead; the TV asks first, since nothing is encrypted then.

### "It isn't a RomM server"

Something else answered. If RomM sits behind a sign-in page (Authelia, authentik, Cloudflare Access), the TV gets that page rather than RomM. Let RomM's `/api/` addresses past it, which RomM protects with the TV's own sign-in, and `/assets/`, where cover art comes from.

Parlorcade needs RomM 5.5 or newer.

### The pairing code doesn't work

A code lasts a few minutes, and the TV shows a new one when it runs out. Scan the code on the screen now, and sign in to RomM on your phone first if it asks. Typing the link instead? Include the end of it, after `user_code=`. Your RomM account needs permission to add devices.

### The TV says it was signed out

Its device was deleted in RomM, or RomM no longer knows it. Scan the new code to pair again. Your games and saves are still on the TV.

## Games and storage

### A trailer doesn't play

Trailers open in the TV's YouTube app. If it isn't on the TV, install it from LG's app store, or YouTube AdFree from Homebrew Channel: either works. Games without a trailer in RomM have no Trailer button.

### A game is missing from the Library

- **On this TV**, beside search, hides everything that isn't installed. Switch it off.
- Systems without an emulator for LG TVs are at the very end of the list, under "No emulator yet". Their games can't be installed.
- Parlorcade shows what RomM knows about. If you just added the game, scan the library in RomM first.

### A game sent from RomM doesn't arrive

The TV has to be on. It checks every 15 seconds, and a request waits in RomM until then. If games go to a USB drive and it isn't plugged in, requests wait for the drive too.

### "A different file of your own is already there"

The game would go where you have a file with the same name, and Parlorcade doesn't replace files it didn't put there. Move or rename yours, then install again.

### The USB drive isn't offered, or "isn't plugged in"

- Check that the TV itself sees the drive, then go to **This TV → Change setup** and choose it under Storage.
- Drives formatted as exFAT and NTFS have both been used with Parlorcade.
- Reformatting a drive gives it a new identity, so choose it again afterward.
- Hubs and long cables can leave a drive short of power. Try the TV's own port.

## Playing

### A game goes straight back to Parlorcade

A message says why, with RetroArch's own error under it.

| It says | What to do |
| --- | --- |
| A BIOS file the emulator needs is missing | Add the file to that system's firmware in RomM, then press Play again. The TV checks for it each time. |
| The emulator couldn't open the game's files | Remove the game and install it again. If it still fails, the file may be damaged or of a kind this emulator doesn't read. Arcade games need the ROM set made for their emulator: FBNeo, or MAME 2003-Plus. |
| The emulator itself couldn't be loaded | Restart the TV and try again. If it's the same, please report it. |
| The emulator closed right away | It may have crashed. Try another game on the same system to see whether it's the game or the emulator. |

### A game is slow or the sound crackles

Some systems are too much for some TVs. On the two TVs tried so far, 8- and 16-bit systems, PlayStation, Nintendo 64 and arcade games ran at or close to full speed in a short test. Saturn, Nintendo DS, 3DO and PC-FX did on the faster TV only, and Jaguar and CD-i on neither. PSP and Dreamcast haven't been tried. See [tested TVs](tested-tvs.md).

If even simple games run slowly, turn the TV off at the wall for ten seconds. One TV had got stuck refreshing its screen 50 times a second instead of 60, which slows down 60 Hz games, and a restart fixed it.

### An emulator got worse, or has a bug that's fixed in a newer one

Under **This TV → Emulator builds**, choose **Standard** to go back from nightly builds, or **Nightly** to get libretro's latest. [Where emulators come from](how-it-works.md#where-emulators-come-from) explains the difference.

### Getting back out of a game

Press **Select + Start** on a controller to open RetroArch's menu, then choose **Close Content**. That returns to Parlorcade.

### What the buttons on a controller do

| Button | In Parlorcade |
| --- | --- |
| D-pad, Cross (A), Circle (B) | Move, open, back |
| L1, R1 | The previous or next section: Home, Library, Online, This TV |
| L2, R2 | The previous or next letter, in a list long enough to have the alphabet beside it |

These have only been tried with a DualSense. Its Create button opens LG's own game screen; that's the TV, not Parlorcade. In a game, the buttons are RetroArch's.

### A Bluetooth controller won't connect

Pair it in the TV's own Bluetooth settings. A controller that belongs to a console usually wakes that console instead: turn the console off fully first.

### Saves don't show up on another device

A save goes to RomM a few seconds after RetroArch closes. Close the game with **Close Content** rather than switching the TV off; if the TV goes off first, the save is sent the next time it's on. On the other device, start the game after that. A few emulators keep one save file for every game, such as PlayStation's shared memory card; those sync between TVs, but RomM doesn't show them under a game.

### RetroArch reports a conflict

The TV and RomM have different saves for a game, and nothing says which one is newer. That happens when a game was played on two devices without syncing in between, after installing Parlorcade again, or after switching to another RomM server or account that has a save for it too.

If the TV's save is an older one of the same game that RomM still has, Parlorcade takes the newest from RomM by itself. Otherwise it asks which one to keep when you start the game. **Decide later** starts it with the TV's save, which doesn't sync until you choose. It asks again once either save has changed or the TV has restarted. **This TV → Saves that differ** lists them all, and is only there if there are any.

Some emulators add a number to a save's name, such as `Game.0.srm` for some 3DO games. Parlorcade doesn't ask about those when you start the game, so choose under **This TV → Saves that differ**.

The save you didn't choose stays on the TV, under **This TV → Saves set aside**, as **Replaced** with the game's name and the time you chose. To use it after all, select it there and choose **Use this one instead**. It's then in use on the TV and in RomM, and the save it takes the place of is set aside, so you can switch back. It needs RomM, and RetroArch has to be closed.

### Pairing with another account

If the TV has saves from another account, Parlorcade asks about them right after pairing. **Start fresh** sets them aside on the TV; **Keep them here** sends them to the new account where it has none. If a save differs on both sides, Parlorcade asks which to keep, [as above](#retroarch-reports-a-conflict).

- **Saves you set aside come back** when their account is paired again and you choose **Start fresh**. If you chose **Keep them here** by mistake, the ones already sent are in the new account's RomM and have to be deleted there.
- **To free the space**, open **This TV → Saves set aside**. Deleting a set there is final: a save that never reached RomM is gone.
- **It says to close RetroArch first:** a running game would write its save again as it closes.
- **It asks "Whose saves are on this TV?"** Its note of that was damaged, by a power cut for example. If they're yours, choose **Keep them here**. That's also the answer if you're asked about your own saves after an update: the TV was signed out of RomM then, and couldn't look up whose they were.
- **A game doesn't start, as saves are still being moved:** close RetroArch, or restart the TV, and the move is finished. If it keeps coming back, the message says what went wrong. Both sets are in RetroArch's folder: the one in use in `saves` and `states`, the others in `parlorcade-saves`.
- **RetroAchievements is signed out:** starting fresh sets the sign-in aside too, so one person doesn't earn for another. Sign in under **This TV → Achievements**. The other account's comes back with it.
- **RomM shows a device named RetroArch:** RomM adds one for each user whose RetroArch syncs, next to the TV. It's the same TV.
- The play time shown on the TV stays as it is.

## Playing online

### "Network play connection could not be established"

Both players need exactly the same game file. Two copies of "the same" game from different places often differ, and RetroArch compares them. The simplest fix is for both to install it from the same RomM server. The emulator has to match as well.

### The other screen shows something different

The two emulators are probably different builds, so the running game couldn't be copied across. On the device that is hosting, open RetroArch's menu and choose **Restart**. Both then start from the beginning, in step.

### A handheld doesn't show up in Online

- Put the handheld on the same network as the TV. A guest network usually keeps devices apart.
- Start the game on it from RetroArch's own **Netplay** menu. A handheld's own network play menu, such as muOS's, speaks a different language.
- Open Online again: it searches each time.
- Still nothing? Open the game on the TV, choose **Play online → Join by address** and type the handheld's address.

## Achievements

### Unlocks don't appear in Parlorcade

Ones you earn on this TV show as soon as you leave the game, if you started it from Parlorcade.

Ones you earn anywhere else come from RomM, so your RomM profile needs your RetroAchievements username, and they show after RomM next syncs with RetroAchievements. By default RomM only does that when you ask it to, on your RomM profile. To have it sync every day at 4 AM, set `ENABLE_SCHEDULED_RETROACHIEVEMENTS_PROGRESS_SYNC=true` on the RomM server; `SCHEDULED_RETROACHIEVEMENTS_PROGRESS_SYNC_CRON` changes when.

If RomM has a different RetroAchievements username than the one signed in on the TV, Parlorcade shows the progress of RomM's.

### No achievements in a game you joined

Parlorcade turns them off while the TV has joined someone else's game, because RetroArch 1.22.2 can crash with them on. They work when you host, and in every other game.

### A game has no achievements

RetroAchievements only covers some games, and only particular versions of the file. RomM shows whether it recognized yours.

## Asking for help

[Open an issue](https://github.com/parlorcade/parlorcade/issues/new/choose) with what you did and what the TV showed. For a TV that works, or doesn't, use **This TV → Report this TV** and scan the code.

If you can sign in to the TV over SSH, the end of the service's log helps:

```sh
tail -n 80 /var/lib/parlorcade/service.log
```

It holds no passwords, but it does show your server's address and game names. Remove what you'd rather not share.

## Removing Parlorcade

Choose **This TV → Remove Parlorcade**, tick what else to delete, and uninstall the app with the last button. If you already uninstalled it in the Homebrew Channel, its background service puts RetroArch's settings back and stops. The settings are back within seconds. Stopping waits until RetroArch is closed, and takes a few minutes longer if emulators have to be moved from a USB drive. Your games stay. To delete those as well, or if the TV restarted while emulators were being moved, install Parlorcade again and remove it from inside the app.

See [removing it](how-it-works.md#removing-it) for what each way leaves behind.
