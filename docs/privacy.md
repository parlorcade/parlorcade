# Privacy

The Parlorcade project runs no accounts, analytics, crash reporting or telemetry, and nothing is sent to it. Your TV talks to your RomM server and the services you choose to use.

The TV connects to:

| Where | When | What |
| --- | --- | --- |
| **Your RomM server** | All the time while the TV is on | The device token, to list your library, download games, BIOS and art, and sync saves. Every 15 seconds it checks for install requests. It also gets the TV's name, an id made from its network (MAC) address, the game being played, and how long you played it. |
| **repo.webosbrew.org** | During setup, if RetroArch isn't installed | Asks for the latest RetroArch package (the Homebrew Channel then downloads it). |
| **retroarch-cores.webosbrew.org** | During setup, when a system needs an emulator, and when you open **This TV → Emulator builds** | Downloads emulators (cores), only over an encrypted connection. |
| **buildbot.libretro.com** | When you open **This TV → Emulator builds**, and for every emulator once you choose **Nightly** there | Looks up the latest nightly builds and downloads them, only over an encrypted connection. |
| **retroachievements.org** | Only if you sign in to RetroAchievements | Your username and password once, to get a token; then RetroArch uses the token. The password isn't kept. |
| **media.retroachievements.org** | When an achievement's badge is shown that RomM has no copy of | Downloads the picture. No account needed or sent. |
| **lobby.libretro.com** | Only on the Online screen, and when you host a game on the internet | Lists hosted games. Hosting, with or without a code, publishes your TV's name, the game and a connection address in the public lobby. This connection isn't encrypted; libretro doesn't offer one that is. |
| **libretro's relay** (relay.retroarch.com) | Only during a private or open online game | Passes the game between the players. |
| **The other player's device** | When you join a game that isn't on the relay, or by address, or host on your home network | A direct connection, so each side sees the other's network address. |
| **Your home network** | When you open the Online screen | A broadcast asking whether any RetroArch is hosting a game. |
| **YouTube app** | Only when you play a trailer | Opens the TV's YouTube app on the trailer RomM has for the game. |
| **Home Assistant** | Only if you set it up (see [how it works](how-it-works.md#home-assistant)) | What's being played. |

**Report this TV** sends nothing from the TV. It shows a QR code of a GitHub form filled in with the TV's model, chip and versions, which checks passed, and the systems (not the games) you've played, all of it readable on the screen. GitHub gets it when you open the form on your phone, and it's public once you submit it.

The Homebrew Channel reads the app list of every repository you've added to it. Parlorcade's list and package are on GitHub Pages (parlorcade.github.io), so GitHub sees your network address when the TV fetches them, or when you visit the website.

Your token goes only to the RomM server that gave it, never along with a redirect to another. If your server's address starts with `http://`, that token and your saves cross your network unencrypted; setup asks before it uses such an address.

Kept on the TV, in a folder only root can read: the RomM device token, the RetroAchievements token, the service's keys, and your settings. Your RomM password is never asked for.

Two of those also have to be where other programs on the TV could read them, because webOS makes the folders of installed apps open to all of them:

- RetroArch's settings (`retroarch.cfg`) hold the RetroAchievements token, the password for the save sync relay (which only works on the TV itself) and, during an online game, that game's code.
- The app's folder holds the key the app uses to talk to the service (`key.js`).

The RomM token isn't in either. Web pages can't read them.
